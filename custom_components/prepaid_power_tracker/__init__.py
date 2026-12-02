"""The Prepaid Power Tracker integration."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_ACTUAL_METER_UNITS,
    ATTR_COST,
    ATTR_HOUSEHOLD,
    ATTR_NOTE,
    ATTR_PURCHASE_ID,
    ATTR_SPLIT_MODE,
    ATTR_STATUS,
    ATTR_TOKEN,
    ATTR_UNITS,
    CARD_FILENAME,
    CARD_URL,
    DOMAIN,
    HOUSEHOLD_IDS,
    SERVICE_CALIBRATE_METER,
    SERVICE_DELETE_PURCHASE,
    SERVICE_MARK_VOUCHER_LOADED,
    SERVICE_RECORD_PURCHASE,
    SERVICE_SET_BALANCE,
    SPLIT_MODE_EQUAL,
    SPLIT_MODE_PROPORTIONAL,
    STATUS_LOADED,
    VERSION,
    VOUCHER_STATUSES,
)
from .coordinator import PrepaidPowerCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]

SERVICE_RECORD_PURCHASE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_HOUSEHOLD): vol.In(HOUSEHOLD_IDS),
        vol.Required(ATTR_UNITS): vol.All(vol.Coerce(float), vol.Range(min=0.001)),
        vol.Optional(ATTR_COST): vol.All(vol.Coerce(float), vol.Range(min=0.0)),
        vol.Optional(ATTR_NOTE, default=""): cv.string,
        vol.Optional(ATTR_TOKEN, default=""): cv.string,
        vol.Optional(ATTR_STATUS, default=STATUS_LOADED): vol.In(VOUCHER_STATUSES),
    }
)

SERVICE_MARK_VOUCHER_LOADED_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_PURCHASE_ID): cv.string,
    }
)

SERVICE_DELETE_PURCHASE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_PURCHASE_ID): cv.string,
    }
)

SERVICE_CALIBRATE_METER_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ACTUAL_METER_UNITS): vol.All(
            vol.Coerce(float), vol.Range(min=0.0)
        ),
        vol.Optional(ATTR_SPLIT_MODE, default=SPLIT_MODE_PROPORTIONAL): vol.In(
            (SPLIT_MODE_PROPORTIONAL, SPLIT_MODE_EQUAL)
        ),
    }
)

SERVICE_SET_BALANCE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_HOUSEHOLD): vol.In(HOUSEHOLD_IDS),
        vol.Required(ATTR_UNITS): vol.Coerce(float),
    }
)


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Serve and auto-register the bundled Lovelace card once."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get("frontend_registered"):
        return

    www_dir = Path(__file__).parent / "www"
    card_path = www_dir / CARD_FILENAME
    if card_path.exists():
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(card_path), cache_headers=False)]
        )
        add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
        domain_data["frontend_registered"] = True
        _LOGGER.debug("Registered Prepaid Power Tracker Lovelace card at %s", CARD_URL)


async def _async_resolve_username(hass: HomeAssistant, call: ServiceCall) -> str:
    """Resolve the display name of the logged-in HA user who triggered the service."""
    user_id = call.context.user_id
    if not user_id:
        return "System"
    user = await hass.auth.async_get_user(user_id)
    if user and user.name:
        return user.name
    return user_id


def _get_coordinator(hass: HomeAssistant) -> PrepaidPowerCoordinator:
    coordinators: dict[str, PrepaidPowerCoordinator] = hass.data.get(DOMAIN, {}).get(
        "entries", {}
    )
    if not coordinators:
        raise HomeAssistantError("Prepaid Power Tracker is not configured")
    return next(iter(coordinators.values()))


def _async_register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if hass.services.has_service(DOMAIN, SERVICE_RECORD_PURCHASE):
        return

    async def handle_record_purchase(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass)
        submitted_by = await _async_resolve_username(hass, call)
        try:
            await coordinator.async_record_purchase(
                household_id=call.data[ATTR_HOUSEHOLD],
                units=call.data[ATTR_UNITS],
                cost=call.data.get(ATTR_COST),
                note=call.data.get(ATTR_NOTE, ""),
                token=call.data.get(ATTR_TOKEN, ""),
                status=call.data.get(ATTR_STATUS, STATUS_LOADED),
                submitted_by=submitted_by,
                user_id=call.context.user_id,
            )
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_mark_voucher_loaded(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass)
        loaded_by = await _async_resolve_username(hass, call)
        try:
            await coordinator.async_mark_voucher_loaded(
                purchase_id=call.data[ATTR_PURCHASE_ID],
                loaded_by=loaded_by,
            )
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_delete_purchase(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass)
        try:
            await coordinator.async_delete_purchase(call.data[ATTR_PURCHASE_ID])
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_calibrate_meter(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass)
        submitted_by = await _async_resolve_username(hass, call)
        try:
            await coordinator.async_calibrate_meter(
                actual_meter_units=call.data[ATTR_ACTUAL_METER_UNITS],
                split_mode=call.data[ATTR_SPLIT_MODE],
                submitted_by=submitted_by,
            )
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_set_balance(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass)
        try:
            await coordinator.async_set_balance(
                household_id=call.data[ATTR_HOUSEHOLD],
                units=call.data[ATTR_UNITS],
            )
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_RECORD_PURCHASE,
        handle_record_purchase,
        schema=SERVICE_RECORD_PURCHASE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_MARK_VOUCHER_LOADED,
        handle_mark_voucher_loaded,
        schema=SERVICE_MARK_VOUCHER_LOADED_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_PURCHASE,
        handle_delete_purchase,
        schema=SERVICE_DELETE_PURCHASE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CALIBRATE_METER,
        handle_calibrate_meter,
        schema=SERVICE_CALIBRATE_METER_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_BALANCE,
        handle_set_balance,
        schema=SERVICE_SET_BALANCE_SCHEMA,
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Prepaid Power Tracker from a config entry."""
    await _async_register_frontend(hass)

    coordinator = PrepaidPowerCoordinator(hass, entry)
    await coordinator.async_initialize()

    domain_data = hass.data.setdefault(DOMAIN, {})
    domain_data.setdefault("entries", {})[entry.entry_id] = coordinator

    _async_register_services(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entries: dict[str, Any] = hass.data.get(DOMAIN, {}).get("entries", {})
        coordinator: PrepaidPowerCoordinator | None = entries.pop(entry.entry_id, None)
        if coordinator is not None:
            await coordinator.async_shutdown()
    return unload_ok
