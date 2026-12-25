"""Add a printer from the Home Assistant interface."""

from __future__ import annotations

from collections.abc import Mapping
import logging
import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_ACCESS_CODE,
    CONF_AI_ENTITY,
    CONF_BY_LAYER,
    CONF_CAMERA,
    CONF_COMPARE,
    CONF_INTERVAL,
    CONF_LIGHT,
    CONF_NOTIFY,
    CONF_REACTION,
    CONF_REFERENCE_EVERY,
    CONF_SERIAL,
    CONF_VERIFY_CERT,
    CONF_WATCH,
    DEFAULT_INTERVAL,
    DEFAULT_REFERENCE_EVERY,
    DOMAIN,
    MODELS,
    REACTION_NOTIFY,
    REACTION_PAUSE,
    REACTION_STOP,
)
from .errors import CannotConnect, CertificateError, InvalidAuth, PrintDropError
from .printer import PrinterFiles, check_link, create_ssl_context, read_serial

_LOGGER = logging.getLogger(__name__)

_SERIAL = re.compile(r"[0-9A-Z]{15}")
_PASSWORD = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)


def _check(host: str, access_code: str, verify: bool, expected: str | None) -> str:
    """Try both connections and return the serial number. Blocks."""
    serial = read_serial(host, verify)
    if not _SERIAL.fullmatch(serial):
        raise CertificateError("certificate", "Not a Bambu Lab printer.")
    if expected is not None and serial != expected:
        raise PrintDropError("wrong_printer", "This is a different printer.")
    context = create_ssl_context(serial, verify)
    check_link(host, serial, access_code, context)
    PrinterFiles(host, access_code, context).test()
    return serial


class PrintDropConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the address and access code. The serial number is read for the user."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the print watcher's settings."""
        return WatcherOptionsFlow()

    async def _async_try(
        self, data: Mapping[str, Any], expected: str | None = None
    ) -> tuple[str | None, dict[str, str]]:
        try:
            serial = await self.hass.async_add_executor_job(
                _check,
                data[CONF_HOST],
                data[CONF_ACCESS_CODE],
                data[CONF_VERIFY_CERT],
                expected,
            )
        except InvalidAuth:
            return None, {CONF_ACCESS_CODE: "invalid_auth"}
        except CertificateError:
            return None, {"base": "certificate"}
        except CannotConnect as err:
            return None, {"base": err.code}
        except PrintDropError as err:
            return None, {
                "base": "wrong_printer" if err.code == "wrong_printer" else "unknown"
            }
        except Exception:
            _LOGGER.exception("Unexpected error while adding a printer")
            return None, {"base": "unknown"}
        return serial, {}

    def _form(
        self, step: str, data: Mapping[str, Any], errors: dict[str, str]
    ) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOST, description={"suggested_value": data.get(CONF_HOST)}
                    ): str,
                    # Never sent back to the browser, also not after an error.
                    vol.Required(CONF_ACCESS_CODE): _PASSWORD,
                    vol.Required(
                        CONF_VERIFY_CERT, default=data.get(CONF_VERIFY_CERT, True)
                    ): bool,
                }
            ),
            errors=errors,
        )

    @staticmethod
    def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
        return {
            **user_input,
            CONF_HOST: user_input[CONF_HOST].strip(),
            CONF_ACCESS_CODE: user_input[CONF_ACCESS_CODE].strip(),
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a printer."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = self._clean(user_input)
            serial, errors = await self._async_try(data)
            if serial:
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_configured(updates=data)
                model = MODELS.get(serial[:3], ("Bambu Lab printer", None))[0]
                return self.async_create_entry(
                    title=model, data={**data, CONF_SERIAL: serial}
                )
        return self._form("user", user_input or {}, errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address or access code."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = self._clean(user_input)
            serial, errors = await self._async_try(data, entry.data[CONF_SERIAL])
            if serial:
                return self.async_update_reload_and_abort(entry, data_updates=data)
        return self._form("reconfigure", user_input or entry.data, errors)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """The printer refused the access code, which changes when it is refreshed."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new access code."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {
                **entry.data,
                CONF_ACCESS_CODE: user_input[CONF_ACCESS_CODE].strip(),
            }
            serial, errors = await self._async_try(data, entry.data[CONF_SERIAL])
            if serial:
                return self.async_update_reload_and_abort(entry, data_updates=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_ACCESS_CODE): _PASSWORD}),
            description_placeholders={"name": entry.title},
            errors=errors,
        )


class WatcherOptionsFlow(OptionsFlow):
    """Settings of the print watcher."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask who looks, how often, and what to do about a failed print."""
        options = self.config_entry.options
        if user_input is not None:
            data = {**user_input, CONF_INTERVAL: int(user_input[CONF_INTERVAL])}
            # The switch lives elsewhere. Without an AI there is nothing to switch on.
            data[CONF_WATCH] = bool(
                options.get(CONF_WATCH) and user_input.get(CONF_AI_ENTITY)
            )
            data[CONF_REFERENCE_EVERY] = int(data[CONF_REFERENCE_EVERY])
            data[CONF_COMPARE] = bool(options.get(CONF_COMPARE))
            return self.async_create_entry(data=data)

        phones = sorted(
            service
            for service in self.hass.services.async_services_for_domain("notify")
            if service.startswith("mobile_app_")
        )
        chosen = options.get(CONF_NOTIFY, [])

        def suggested(key: str) -> dict[str, Any]:
            return {"suggested_value": options.get(key)}

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_AI_ENTITY, description=suggested(CONF_AI_ENTITY)
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="ai_task")
                    ),
                    vol.Optional(
                        CONF_CAMERA, description=suggested(CONF_CAMERA)
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="camera")
                    ),
                    vol.Required(
                        CONF_INTERVAL,
                        default=options.get(CONF_INTERVAL, DEFAULT_INTERVAL),
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=30, max=900, step=10, unit_of_measurement="s"
                        )
                    ),
                    vol.Required(
                        CONF_BY_LAYER, default=options.get(CONF_BY_LAYER, False)
                    ): bool,
                    vol.Required(
                        CONF_REFERENCE_EVERY,
                        default=options.get(
                            CONF_REFERENCE_EVERY, DEFAULT_REFERENCE_EVERY
                        ),
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=1,
                            max=100,
                            step=1,
                            mode=selector.NumberSelectorMode.BOX,
                            unit_of_measurement="layers",
                        )
                    ),
                    vol.Required(
                        CONF_REACTION,
                        default=options.get(CONF_REACTION, REACTION_PAUSE),
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[REACTION_PAUSE, REACTION_STOP, REACTION_NOTIFY],
                            translation_key="reaction",
                        )
                    ),
                    vol.Optional(CONF_NOTIFY, default=chosen): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(
                                    value=phone,
                                    label=phone.removeprefix("mobile_app_")
                                    .replace("_", " ")
                                    .title(),
                                )
                                for phone in sorted({*phones, *chosen})
                            ],
                            multiple=True,
                        )
                    ),
                    vol.Required(
                        CONF_LIGHT, default=options.get(CONF_LIGHT, True)
                    ): bool,
                }
            ),
        )
