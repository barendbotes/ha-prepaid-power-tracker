"""Config flow and options flow for Prepaid Power Tracker."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_CURRENCY,
    CONF_HOUSEHOLD_1_INITIAL_UNITS,
    CONF_HOUSEHOLD_1_NAME,
    CONF_HOUSEHOLD_1_POWER_ENTITY,
    CONF_HOUSEHOLD_1_USER_ID,
    CONF_HOUSEHOLD_2_INITIAL_UNITS,
    CONF_HOUSEHOLD_2_NAME,
    CONF_HOUSEHOLD_2_POWER_ENTITY,
    CONF_HOUSEHOLD_2_USER_ID,
    CONF_LOW_BALANCE_THRESHOLD,
    DEFAULT_CURRENCY,
    DEFAULT_HOUSEHOLD_1_NAME,
    DEFAULT_HOUSEHOLD_2_NAME,
    DEFAULT_LOW_BALANCE_THRESHOLD,
    DOMAIN,
)

POWER_ENTITY_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(domain="sensor", device_class="power")
)


async def _async_build_user_selector(hass: HomeAssistant) -> selector.SelectSelector:
    """Build a dropdown of non-system Home Assistant users for household mapping."""
    users = await hass.auth.async_get_users()
    options: list[selector.SelectOptionDict] = [
        selector.SelectOptionDict(value="", label="(None)")
    ]
    for user in users:
        if not user.system_generated and user.is_active:
            label = user.name or user.id
            options.append(selector.SelectOptionDict(value=user.id, label=label))
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=options,
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


class PrepaidPowerTrackerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Prepaid Power Tracker."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            if not user_input.get(CONF_HOUSEHOLD_1_NAME, "").strip():
                errors[CONF_HOUSEHOLD_1_NAME] = "name_required"
            elif not user_input.get(CONF_HOUSEHOLD_2_NAME, "").strip():
                errors[CONF_HOUSEHOLD_2_NAME] = "name_required"
            elif (
                user_input.get(CONF_HOUSEHOLD_2_POWER_ENTITY)
                and user_input.get(CONF_HOUSEHOLD_1_POWER_ENTITY)
                == user_input.get(CONF_HOUSEHOLD_2_POWER_ENTITY)
            ):
                errors[CONF_HOUSEHOLD_2_POWER_ENTITY] = "same_sensor"
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Prepaid Power Tracker",
                    data=user_input,
                )

        user_selector = await _async_build_user_selector(self.hass)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOUSEHOLD_1_NAME, default=DEFAULT_HOUSEHOLD_1_NAME
                ): selector.TextSelector(),
                vol.Required(CONF_HOUSEHOLD_1_POWER_ENTITY): POWER_ENTITY_SELECTOR,
                vol.Optional(
                    CONF_HOUSEHOLD_1_INITIAL_UNITS, default=0.0
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=-10000,
                        max=100000,
                        step=0.1,
                        unit_of_measurement="kWh",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(CONF_HOUSEHOLD_1_USER_ID, default=""): user_selector,
                vol.Required(
                    CONF_HOUSEHOLD_2_NAME, default=DEFAULT_HOUSEHOLD_2_NAME
                ): selector.TextSelector(),
                vol.Optional(CONF_HOUSEHOLD_2_POWER_ENTITY): POWER_ENTITY_SELECTOR,
                vol.Optional(
                    CONF_HOUSEHOLD_2_INITIAL_UNITS, default=0.0
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=-10000,
                        max=100000,
                        step=0.1,
                        unit_of_measurement="kWh",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(CONF_HOUSEHOLD_2_USER_ID, default=""): user_selector,
                vol.Optional(
                    CONF_CURRENCY, default=DEFAULT_CURRENCY
                ): selector.TextSelector(),
                vol.Optional(
                    CONF_LOW_BALANCE_THRESHOLD,
                    default=DEFAULT_LOW_BALANCE_THRESHOLD,
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=10000,
                        step=1,
                        unit_of_measurement="kWh",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> PrepaidPowerTrackerOptionsFlow:
        return PrepaidPowerTrackerOptionsFlow(config_entry)


class PrepaidPowerTrackerOptionsFlow(config_entries.OptionsFlow):
    """Handle options flow so sensors, names, users, or thresholds can be updated anytime."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {**self._config_entry.data, **self._config_entry.options}

        if user_input is not None:
            if (
                user_input.get(CONF_HOUSEHOLD_2_POWER_ENTITY)
                and user_input.get(CONF_HOUSEHOLD_1_POWER_ENTITY)
                == user_input.get(CONF_HOUSEHOLD_2_POWER_ENTITY)
            ):
                errors[CONF_HOUSEHOLD_2_POWER_ENTITY] = "same_sensor"
            else:
                return self.async_create_entry(title="", data=user_input)

        user_selector = await _async_build_user_selector(self.hass)

        schema_dict: dict[Any, Any] = {
            vol.Required(
                CONF_HOUSEHOLD_1_NAME,
                default=current.get(CONF_HOUSEHOLD_1_NAME, DEFAULT_HOUSEHOLD_1_NAME),
            ): selector.TextSelector(),
            vol.Required(
                CONF_HOUSEHOLD_1_POWER_ENTITY,
                default=current.get(CONF_HOUSEHOLD_1_POWER_ENTITY),
            ): POWER_ENTITY_SELECTOR,
            vol.Optional(
                CONF_HOUSEHOLD_1_USER_ID,
                default=current.get(CONF_HOUSEHOLD_1_USER_ID, ""),
            ): user_selector,
            vol.Required(
                CONF_HOUSEHOLD_2_NAME,
                default=current.get(CONF_HOUSEHOLD_2_NAME, DEFAULT_HOUSEHOLD_2_NAME),
            ): selector.TextSelector(),
        }

        h2_sensor = current.get(CONF_HOUSEHOLD_2_POWER_ENTITY)
        if h2_sensor:
            schema_dict[
                vol.Optional(CONF_HOUSEHOLD_2_POWER_ENTITY, default=h2_sensor)
            ] = POWER_ENTITY_SELECTOR
        else:
            schema_dict[vol.Optional(CONF_HOUSEHOLD_2_POWER_ENTITY)] = (
                POWER_ENTITY_SELECTOR
            )

        schema_dict[
            vol.Optional(
                CONF_HOUSEHOLD_2_USER_ID,
                default=current.get(CONF_HOUSEHOLD_2_USER_ID, ""),
            )
        ] = user_selector

        schema_dict[
            vol.Optional(
                CONF_CURRENCY,
                default=current.get(CONF_CURRENCY, DEFAULT_CURRENCY),
            )
        ] = selector.TextSelector()
        schema_dict[
            vol.Optional(
                CONF_LOW_BALANCE_THRESHOLD,
                default=current.get(
                    CONF_LOW_BALANCE_THRESHOLD, DEFAULT_LOW_BALANCE_THRESHOLD
                ),
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=10000,
                step=1,
                unit_of_measurement="kWh",
                mode=selector.NumberSelectorMode.BOX,
            )
        )

        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(schema_dict), errors=errors
        )
