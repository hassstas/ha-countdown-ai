from __future__ import annotations

import asyncio
import base64

import aiohttp

BASE = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"

MODELS = {
    "flux-1-schnell": "@cf/black-forest-labs/flux-1-schnell",
    "flux-2-klein-4b": "@cf/black-forest-labs/flux-2-klein-4b",
}


class CloudflareError(Exception):
    """Ошибка запроса к Cloudflare."""


class CloudflareAuthError(CloudflareError):
    """Неверный токен или нет прав."""


async def async_generate_image(
    session: aiohttp.ClientSession,
    account_id: str,
    token: str,
    prompt: str,
    steps: int = 6,
    model: str = "flux-1-schnell",
    width: int | None = None,
    height: int | None = None,
) -> bytes:
    url = BASE.format(account=account_id, model=MODELS[model])
    kwargs: dict = {}
    if model == "flux-2-klein-4b":
        form = aiohttp.FormData(default_to_multipart=True)
        form.add_field("prompt", prompt[:2000])
        if width:
            form.add_field("width", str(width))
        if height:
            form.add_field("height", str(height))
        kwargs["data"] = form
    else:
        kwargs["json"] = {"prompt": prompt[:2000], "steps": steps}

    try:
        async with session.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=aiohttp.ClientTimeout(total=50),
            **kwargs,
        ) as resp:
            if resp.status in (401, 403):
                raise CloudflareAuthError(f"HTTP {resp.status}")
            if resp.status < 400 and resp.content_type.startswith("image/"):
                return await resp.read()
            body = await resp.json(content_type=None)
            status = resp.status
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        raise CloudflareError(str(err)) from err

    if status >= 400 or not body.get("success", True):
        raise CloudflareError(str(body.get("errors") or status))
    image = (body.get("result") or {}).get("image")
    if not image:
        raise CloudflareError("В ответе нет картинки")
    return base64.b64decode(image)