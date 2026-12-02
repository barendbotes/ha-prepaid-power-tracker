"""Sensor entities for Prepaid Power Tracker."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, HOUSEHOLD_1_ID, HOUSEHOLD_2_ID, VERSION
from .coordinator import PrepaidPowerCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Prepaid Power Tracker sensors."""
    coordinator: PrepaidPowerCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]

    entities: list[SensorEntity] = [
        NextToPaySensor(coordinator, entry),
        CombinedRemainingUnitsSensor(coordinator, entry),
        EstimatedDaysRemainingSensor(coordinator, entry),
    ]

    for household_id in (HOUSEHOLD_1_ID, HOUSEHOLD_2_ID):
        entities.extend(
            [
                HouseholdRemainingUnitsSensor(coordinator, entry, household_id),
                HouseholdMonthlyUsageSensor(coordinator, entry, household_id),
                HouseholdTotalUsageSensor(coordinator, entry, household_id),
            ]
        )

    async_add_entities(entities)


class PrepaidPowerBaseSensor(SensorEntity):
    """Base sensor with shared device info and coordinator subscription."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self, coordinator: PrepaidPowerCoordinator, entry: ConfigEntry
    ) -> None:
        self.coordinator = coordinator
        self._entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Prepaid Power Tracker",
            manufacturer="Custom",
            model="2-Household Prepaid Splitter",
            sw_version=VERSION,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            self.coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


class HouseholdRemainingUnitsSensor(PrepaidPowerBaseSensor):
    """Remaining prepaid units (kWh) for a household."""

    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:lightning-bolt-circle"

    def __init__(
        self,
        coordinator: PrepaidPowerCoordinator,
        entry: ConfigEntry,
        household_id: str,
    ) -> None:
        super().__init__(coordinator, entry)
        self._household_id = household_id
        hh = coordinator.engine.households[household_id]
        self._attr_unique_id = f"{entry.entry_id}_{household_id}_remaining_units"
        self._attr_name = f"{hh.name} Remaining Units"

    @property
    def native_value(self) -> float:
        return round(
            self.coordinator.engine.households[self._household_id].remaining_units, 3
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        hh = self.coordinator.engine.households[self._household_id]
        return {
            "household_id": self._household_id,
            "household_name": hh.name,
            "power_entity": self.coordinator.get_power_entity(self._household_id),
            "purchased_total_kwh": round(hh.purchased_total_kwh, 3),
            "purchased_total_cost": round(hh.purchased_total_cost, 2),
            "currency": self.coordinator.engine.currency,
            "last_power_w": hh.last_power_w,
        }


class HouseholdMonthlyUsageSensor(PrepaidPowerBaseSensor):
    """Current calendar month kWh usage for a household."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:meter-electric"

    def __init__(
        self,
        coordinator: PrepaidPowerCoordinator,
        entry: ConfigEntry,
        household_id: str,
    ) -> None:
        super().__init__(coordinator, entry)
        self._household_id = household_id
        hh = coordinator.engine.households[household_id]
        self._attr_unique_id = f"{entry.entry_id}_{household_id}_monthly_usage"
        self._attr_name = f"{hh.name} Monthly Usage"

    @property
    def native_value(self) -> float:
        return round(
            self.coordinator.engine.households[self._household_id].monthly_kwh, 4
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        hh = self.coordinator.engine.households[self._household_id]
        return {
            "household_id": self._household_id,
            "current_month": hh.current_month,
            "monthly_history": hh.monthly_history,
        }


class HouseholdTotalUsageSensor(PrepaidPowerBaseSensor):
    """Cumulative lifetime kWh usage (compatible with HA Energy Dashboard)."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 3
    _attr_icon = "mdi:counter"

    def __init__(
        self,
        coordinator: PrepaidPowerCoordinator,
        entry: ConfigEntry,
        household_id: str,
    ) -> None:
        super().__init__(coordinator, entry)
        self._household_id = household_id
        hh = coordinator.engine.households[household_id]
        self._attr_unique_id = f"{entry.entry_id}_{household_id}_total_usage"
        self._attr_name = f"{hh.name} Total Usage"

    @property
    def native_value(self) -> float:
        return round(
            self.coordinator.engine.households[self._household_id].total_kwh, 4
        )


class NextToPaySensor(PrepaidPowerBaseSensor):
    """Indicates which household is closest to zero and next to buy electricity."""

    _attr_icon = "mdi:cash-clock"

    def __init__(
        self, coordinator: PrepaidPowerCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_next_to_pay"
        self._attr_name = "Next to Pay"

    @property
    def native_value(self) -> str:
        return str(self.coordinator.engine.get_next_to_pay()["next_household_name"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        engine = self.coordinator.engine
        nxt = engine.get_next_to_pay()
        combined = round(engine.combined_remaining_units, 3)
        est_days = engine.estimate_days_remaining(dt_util.now())

        households_summary = {}
        for hid, hh in engine.households.items():
            households_summary[hid] = {
                "name": hh.name,
                "remaining_units": round(hh.remaining_units, 3),
                "monthly_kwh": round(hh.monthly_kwh, 3),
                "total_kwh": round(hh.total_kwh, 3),
                "purchased_total_kwh": round(hh.purchased_total_kwh, 3),
                "purchased_total_cost": round(hh.purchased_total_cost, 2),
                "last_power_w": hh.last_power_w,
                "power_entity": self.coordinator.get_power_entity(hid),
                "current_month": hh.current_month,
                "monthly_history": hh.monthly_history,
            }

        pending = [p.to_dict() for p in engine.get_pending_vouchers()]

        return {
            "next_household_id": nxt["next_household_id"],
            "difference_kwh": nxt["difference_kwh"],
            "combined_remaining_units": combined,
            "estimated_days_remaining": est_days,
            "low_balance_threshold": engine.low_balance_threshold,
            "is_low_balance": combined <= engine.low_balance_threshold,
            "currency": engine.currency,
            "households": households_summary,
            "user_household_map": self.coordinator.get_user_household_map(),
            "pending_vouchers": pending,
            "pending_count": len(pending),
            "recent_purchases": [p.to_dict() for p in engine.purchases[:30]],
            "last_calibration": engine.last_calibration,
        }


class CombinedRemainingUnitsSensor(PrepaidPowerBaseSensor):
    """Combined remaining prepaid units across both households."""

    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:home-lightning-bolt"

    def __init__(
        self, coordinator: PrepaidPowerCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_combined_remaining_units"
        self._attr_name = "Combined Remaining Units"

    @property
    def native_value(self) -> float:
        return round(self.coordinator.engine.combined_remaining_units, 3)


class EstimatedDaysRemainingSensor(PrepaidPowerBaseSensor):
    """Estimated days before combined prepaid units reach zero."""

    _attr_native_unit_of_measurement = UnitOfTime.DAYS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:calendar-clock"

    def __init__(
        self, coordinator: PrepaidPowerCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_estimated_days_remaining"
        self._attr_name = "Estimated Days Remaining"

    @property
    def native_value(self) -> float | None:
        return self.coordinator.engine.estimate_days_remaining(dt_util.now())
