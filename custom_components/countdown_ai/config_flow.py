from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import CloudflareAuthError, CloudflareError, async_generate_image
from .const import (
    CONF_ACCOUNT_ID,
    CONF_API_TOKEN,
    CONF_HEIGHT,
    CONF_MODEL,
    CONF_STEPS,
    CONF_WIDTH,
    DEFAULT_HEIGHT,
    DEFAULT_MODEL,
    DEFAULT_STEPS,
    DEFAULT_WIDTH,
    DOMAIN,
)

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ACCOUNT_ID): str,
        vol.Required(CONF_API_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)

MODEL_OPTIONS = [
    SelectOptionDict(
        value="flux-1-schnell", label="FLUX.1 schnell (размер фиксирован)"
    ),
    SelectOptionDict(
        value="flux-2-klein-4b", label="FLUX.2 klein 4B (свои размеры)"
    ),
]


class CountdownAiConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return CountdownAiOptionsFlow()

    async def _validate(self, user_input) -> str | None:
        try:
            await async_generate_image(
                async_get_clientsession(self.hass),
                user_input[CONF_ACCOUNT_ID].strip(),
                user_input[CONF_API_TOKEN].strip(),
                "test",
                steps=1,
            )
        except CloudflareAuthError:
            return "invalid_auth"
        except CloudflareError:
            return "cannot_connect"
        return None

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors = {}
        if user_input is not None:
            error = await self._validate(user_input)
            if error:
                errors["base"] = error
            else:
                return self.async_create_entry(
                    title="Countdown AI",
                    data={
                        CONF_ACCOUNT_ID: user_input[CONF_ACCOUNT_ID].strip(),
                        CONF_API_TOKEN: user_input[CONF_API_TOKEN].strip(),
                    },
                )
        return self.async_show_form(
            step_id="user", data_schema=SCHEMA, errors=errors
        )

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            error = await self._validate(user_input)
            if error:
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_ACCOUNT_ID: user_input[CONF_ACCOUNT_ID].strip(),
                        CONF_API_TOKEN: user_input[CONF_API_TOKEN].strip(),
                    },
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, entry.data),
            errors=errors,
        )


class CountdownAiOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_MODEL: user_input[CONF_MODEL],
                    CONF_WIDTH: int(user_input[CONF_WIDTH]),
                    CONF_HEIGHT: int(user_input[CONF_HEIGHT]),
                    CONF_STEPS: int(user_input[CONF_STEPS]),
                }
            )

        o = self.config_entry.options
        size = NumberSelectorConfig(
            min=256, max=1920, step=64, mode=NumberSelectorMode.BOX
        )
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_MODEL, default=o.get(CONF_MODEL, DEFAULT_MODEL)
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=MODEL_OPTIONS, mode=SelectSelectorMode.DROPDOWN
                    )
                ),
                vol.Required(
                    CONF_WIDTH, default=o.get(CONF_WIDTH, DEFAULT_WIDTH)
                ): NumberSelector(size),
                vol.Required(
                    CONF_HEIGHT, default=o.get(CONF_HEIGHT, DEFAULT_HEIGHT)
                ): NumberSelector(size),
                vol.Required(
                    CONF_STEPS, default=o.get(CONF_STEPS, DEFAULT_STEPS)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=8, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)