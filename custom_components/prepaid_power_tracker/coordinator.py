"""Coordinator bridging PrepaidPowerEngine with Home Assistant state and storage."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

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
    EVENT_VOUCHER_LOADED,
    EVENT_VOUCHER_PENDING,
    HEARTBEAT_INTERVAL_SECONDS,
    HOUSEHOLD_1_ID,
    HOUSEHOLD_2_ID,
    STATUS_LOADED,
    STATUS_PENDING,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .engine import PrepaidPowerEngine, PurchaseRecord

_LOGGER = logging.getLogger(__name__)


def _parse_power_state(state_str: str | None) -> float | None:
    """Parse a Home Assistant state string into Watts (or None if unavailable)."""
    if state_str is None or state_str in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
        return None
    try:
        val = float(state_str)
    except (ValueError, TypeError):
        return None
    return val if val >= 0 else None


class PrepaidPowerCoordinator:
    """Manages state tracking, persistence, and entity notifications."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{STORAGE_KEY}.{entry.entry_id}"
        )
        self._listeners: list[Callable[[], None]] = []
        self._unsub_state: Callable[[], None] | None = None
        self._unsub_timer: Callable[[], None] | None = None

        cfg = self._merged_config()
        self.engine = PrepaidPowerEngine(
            household_1_name=cfg[CONF_HOUSEHOLD_1_NAME],
            household_2_name=cfg[CONF_HOUSEHOLD_2_NAME],
            household_1_initial_units=cfg.get(CONF_HOUSEHOLD_1_INITIAL_UNITS, 0.0),
            household_2_initial_units=cfg.get(CONF_HOUSEHOLD_2_INITIAL_UNITS, 0.0),
            currency=cfg[CONF_CURRENCY],
            low_balance_threshold=cfg[CONF_LOW_BALANCE_THRESHOLD],
        )

    def _merged_config(self) -> dict[str, Any]:
        """Combine initial entry.data with user-updated entry.options."""
        return {
            CONF_HOUSEHOLD_1_NAME: DEFAULT_HOUSEHOLD_1_NAME,
            CONF_HOUSEHOLD_2_NAME: DEFAULT_HOUSEHOLD_2_NAME,
            CONF_CURRENCY: DEFAULT_CURRENCY,
            CONF_LOW_BALANCE_THRESHOLD: DEFAULT_LOW_BALANCE_THRESHOLD,
            **self.entry.data,
            **self.entry.options,
        }

    def get_power_entity(self, household_id: str) -> str | None:
        cfg = self._merged_config()
        key = (
            CONF_HOUSEHOLD_1_POWER_ENTITY
            if household_id == HOUSEHOLD_1_ID
            else CONF_HOUSEHOLD_2_POWER_ENTITY
        )
        entity_id = cfg.get(key)
        return str(entity_id) if entity_id else None

    def get_user_household_map(self) -> dict[str, str]:
        """Return {ha_user_id: household_id} for configured user assignments."""
        cfg = self._merged_config()
        mapping: dict[str, str] = {}
        u1 = cfg.get(CONF_HOUSEHOLD_1_USER_ID)
        u2 = cfg.get(CONF_HOUSEHOLD_2_USER_ID)
        if u1:
            mapping[str(u1)] = HOUSEHOLD_1_ID
        if u2:
            mapping[str(u2)] = HOUSEHOLD_2_ID
        return mapping

    async def async_initialize(self) -> None:
        """Load persisted state and subscribe to meter power sensors."""
        stored = await self._store.async_load()
        self.engine.load_storage_dict(stored)

        now = dt_util.now()
        self.engine.check_month_rollover(now)

        entity_to_household: dict[str, str] = {}
        for hid in (HOUSEHOLD_1_ID, HOUSEHOLD_2_ID):
            entity_id = self.get_power_entity(hid)
            if entity_id:
                entity_to_household[entity_id] = hid
                st = self.hass.states.get(entity_id)
                power_w = _parse_power_state(st.state if st else None)
                self.engine.ingest_power(hid, power_w, now)

        self._entity_to_household = entity_to_household

        if entity_to_household:
            self._unsub_state = async_track_state_change_event(
                self.hass,
                list(entity_to_household.keys()),
                self._async_on_power_state_change,
            )

        self._unsub_timer = async_track_time_interval(
            self.hass,
            self._async_on_heartbeat,
            timedelta(seconds=HEARTBEAT_INTERVAL_SECONDS),
        )

        await self.async_save()

    async def async_shutdown(self) -> None:
        """Unsubscribe listeners and flush state to disk."""
        if self._unsub_state is not None:
            self._unsub_state()
            self._unsub_state = None
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        await self.async_save()

    @callback
    def async_add_listener(
        self, update_callback: Callable[[], None]
    ) -> Callable[[], None]:
        """Register a sensor update listener."""
        self._listeners.append(update_callback)

        @callback
        def remove_listener() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return remove_listener

    @callback
    def _async_notify_listeners(self) -> None:
        for listener in list(self._listeners):
            listener()

    async def async_save(self) -> None:
        """Persist engine state to Home Assistant storage."""
        await self._store.async_save(self.engine.to_storage_dict())

    async def _async_on_power_state_change(self, event: Event) -> None:
        entity_id: str | None = event.data.get("entity_id")
        if not entity_id or entity_id not in self._entity_to_household:
            return
        household_id = self._entity_to_household[entity_id]
        new_state = event.data.get("new_state")
        power_w = _parse_power_state(new_state.state if new_state else None)

        now = dt_util.now()
        self.engine.ingest_power(household_id, power_w, now)
        self._async_notify_listeners()
        self._store.async_delay_save(self.engine.to_storage_dict, 15.0)

    async def _async_on_heartbeat(self, now: Any) -> None:
        """Periodically integrate steady loads and check monthly rollover."""
        local_now = dt_util.now()
        changed = self.engine.check_month_rollover(local_now)
        for entity_id, household_id in self._entity_to_household.items():
            st = self.hass.states.get(entity_id)
            power_w = _parse_power_state(st.state if st else None)
            delta = self.engine.ingest_power(household_id, power_w, local_now)
            if delta > 0:
                changed = True

        if changed:
            self._async_notify_listeners()
            self._store.async_delay_save(self.engine.to_storage_dict, 30.0)

    async def async_record_purchase(
        self,
        household_id: str,
        units: float,
        cost: float | None = None,
        note: str = "",
        token: str = "",
        status: str = STATUS_LOADED,
        submitted_by: str = "System",
        user_id: str | None = None,
    ) -> PurchaseRecord:
        record = self.engine.record_purchase(
            household_id=household_id,
            units=units,
            now=dt_util.now(),
            cost=cost,
            note=note,
            token=token,
            status=status,
            submitted_by=submitted_by,
            user_id=user_id,
        )
        await self.async_save()
        self._async_notify_listeners()

        event_name = (
            EVENT_VOUCHER_PENDING
            if record.status == STATUS_PENDING
            else EVENT_VOUCHER_LOADED
        )
        self.hass.bus.async_fire(event_name, record.to_dict())
        return record

    async def async_mark_voucher_loaded(
        self,
        purchase_id: str,
        loaded_by: str = "System",
    ) -> PurchaseRecord:
        record = self.engine.mark_voucher_loaded(
            purchase_id=purchase_id,
            now=dt_util.now(),
            loaded_by=loaded_by,
        )
        await self.async_save()
        self._async_notify_listeners()
        self.hass.bus.async_fire(EVENT_VOUCHER_LOADED, record.to_dict())
        return record

    async def async_delete_purchase(self, purchase_id: str) -> PurchaseRecord:
        removed = self.engine.delete_purchase(purchase_id)
        await self.async_save()
        self._async_notify_listeners()
        return removed

    async def async_calibrate_meter(
        self,
        actual_meter_units: float,
        split_mode: str,
        submitted_by: str = "System",
    ) -> dict[str, Any]:
        summary = self.engine.calibrate_meter(
            actual_meter_units=actual_meter_units,
            now=dt_util.now(),
            split_mode=split_mode,
            submitted_by=submitted_by,
        )
        await self.async_save()
        self._async_notify_listeners()
        return summary

    async def async_set_balance(
        self,
        household_id: str,
        units: float,
    ) -> float:
        new_bal = self.engine.set_balance(
            household_id=household_id,
            units=units,
            now=dt_util.now(),
        )
        await self.async_save()
        self._async_notify_listeners()
        return new_bal
