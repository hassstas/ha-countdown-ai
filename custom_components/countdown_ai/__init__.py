from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.loader import async_get_integration

from .api import MODELS, CloudflareError, async_generate_image
from .const import (
    CARD_FILE,
    CARD_URL,
    CONF_ACCOUNT_ID,
    CONF_API_TOKEN,
    CONF_HEIGHT,
    CONF_MODEL,
    CONF_STEPS,
    CONF_WIDTH,
    DEFAULT_MODEL,
    DEFAULT_STEPS,
    DOMAIN,
    IMAGE_DIR,
    IMAGE_URL,
)

_LOGGER = logging.getLogger(__name__)

SAFE_NAME = vol.All(cv.string, vol.Match(r"^[A-Za-z0-9_-]{1,100}$"))
SIZE = vol.All(vol.Coerce(int), vol.Range(min=256, max=1920))

SERVICE_SCHEMA = vol.Schema(
    {
        vol.Required("name"): SAFE_NAME,
        vol.Required("prefix"): SAFE_NAME,
        vol.Required("prompt"): vol.All(cv.string, vol.Length(min=1, max=2000)),
        vol.Optional("model"): vol.In(list(MODELS)),
        vol.Optional("width"): SIZE,
        vol.Optional("height"): SIZE,
        vol.Optional("steps"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=8)
        ),
    }
)


def _save(img_dir: Path, target: Path, prefix: str, data: bytes) -> None:
    target.write_bytes(data)
    for old in img_dir.glob(f"{prefix}_*.jpg"):
        if old != target:
            old.unlink(missing_ok=True)


async def _register_static(hass: HomeAssistant) -> None:
    store = hass.data.setdefault(DOMAIN, {})
    if store.get("static"):
        return
    img_dir = Path(hass.config.path(IMAGE_DIR))
    await hass.async_add_executor_job(
        lambda: img_dir.mkdir(parents=True, exist_ok=True)
    )
    card = Path(__file__).parent / "www" / CARD_FILE
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(IMAGE_URL, str(img_dir), False),
            StaticPathConfig(CARD_URL, str(card), False),
        ]
    )
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
    store["static"] = True
    store["lock"] = asyncio.Lock()


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await _register_static(hass)

    async def handle_generate(call: ServiceCall) -> None:
        entries = hass.config_entries.async_entries(DOMAIN)
        if not entries:
            raise HomeAssistantError("Интеграция Countdown AI не настроена")
        cfg = entries[0].data
        opts = entries[0].options

        name = call.data["name"]
        prefix = call.data["prefix"]
        prompt = call.data["prompt"]
        model = call.data.get("model") or opts.get(CONF_MODEL, DEFAULT_MODEL)
        width = call.data.get("width") or opts.get(CONF_WIDTH)
        height = call.data.get("height") or opts.get(CONF_HEIGHT)
        steps = int(call.data.get("steps") or opts.get(CONF_STEPS, DEFAULT_STEPS))

        img_dir = Path(hass.config.path(IMAGE_DIR))
        target = img_dir / f"{name}.jpg"

        async with hass.data[DOMAIN]["lock"]:
            if await hass.async_add_executor_job(target.exists):
                return
            try:
                image = await async_generate_image(
                    async_get_clientsession(hass),
                    cfg[CONF_ACCOUNT_ID],
                    cfg[CONF_API_TOKEN],
                    prompt,
                    steps=steps,
                    model=model,
                    width=int(width) if width else None,
                    height=int(height) if height else None,
                )
            except CloudflareError as err:
                raise HomeAssistantError(f"Cloudflare: {err}") from err
            await hass.async_add_executor_job(
                _save, img_dir, target, prefix, image
            )

    if not hass.services.has_service(DOMAIN, "generate"):
        hass.services.async_register(
            DOMAIN, "generate", handle_generate, schema=SERVICE_SCHEMA
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if len(hass.config_entries.async_entries(DOMAIN)) <= 1:
        hass.services.async_remove(DOMAIN, "generate")
    return True