"""Pure-Python core engine for Prepaid Power Tracker.

Handles Left Riemann Sum kWh integration, monthly rollover, prepaid unit
balance tracking, pending/loaded voucher ledger management, meter calibration,
and 'Next to Pay' calculation with zero Home Assistant runtime dependency.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any
import uuid

from .const import (
    HOUSEHOLD_1_ID,
    HOUSEHOLD_2_ID,
    HOUSEHOLD_IDS,
    MAX_INTEGRATION_GAP_SECONDS,
    MAX_LEDGER_ENTRIES,
    SPLIT_MODE_EQUAL,
    SPLIT_MODE_PROPORTIONAL,
    STATUS_LOADED,
    STATUS_PENDING,
    VOUCHER_STATUSES,
)


def normalize_voucher_token(token: str) -> str:
    """Strip whitespace/hyphens from a prepaid token and format cleanly in groups of 4."""
    cleaned = "".join(ch for ch in token.strip() if ch.isalnum())
    if not cleaned:
        return ""
    if cleaned.isdigit() and len(cleaned) >= 12:
        return " ".join(cleaned[i : i + 4] for i in range(0, len(cleaned), 4))
    return token.strip()


@dataclass
class HouseholdState:
    """Persistent state for one household's meter and prepaid balance."""

    household_id: str
    name: str
    remaining_units: float = 0.0
    total_kwh: float = 0.0
    monthly_kwh: float = 0.0
    since_calibration_kwh: float = 0.0
    purchased_total_kwh: float = 0.0
    purchased_total_cost: float = 0.0
    current_month: str = ""
    monthly_history: dict[str, float] = field(default_factory=dict)
    last_power_w: float | None = None
    last_update_ts: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HouseholdState:
        return cls(
            household_id=str(data["household_id"]),
            name=str(data["name"]),
            remaining_units=float(data.get("remaining_units", 0.0)),
            total_kwh=float(data.get("total_kwh", 0.0)),
            monthly_kwh=float(data.get("monthly_kwh", 0.0)),
            since_calibration_kwh=float(data.get("since_calibration_kwh", 0.0)),
            purchased_total_kwh=float(data.get("purchased_total_kwh", 0.0)),
            purchased_total_cost=float(data.get("purchased_total_cost", 0.0)),
            current_month=str(data.get("current_month", "")),
            monthly_history={
                str(k): float(v) for k, v in data.get("monthly_history", {}).items()
            },
            last_power_w=(
                None
                if data.get("last_power_w") is None
                else float(data["last_power_w"])
            ),
            last_update_ts=(
                None
                if data.get("last_update_ts") is None
                else float(data["last_update_ts"])
            ),
        )


@dataclass
class PurchaseRecord:
    """Single power purchase / voucher ledger record."""

    id: str
    timestamp: str
    household_id: str
    household_name: str
    units: float
    cost: float | None
    note: str
    submitted_by: str
    user_id: str | None = None
    token: str = ""
    status: str = STATUS_LOADED
    loaded_by: str | None = None
    loaded_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PurchaseRecord:
        return cls(
            id=str(data["id"]),
            timestamp=str(data["timestamp"]),
            household_id=str(data["household_id"]),
            household_name=str(data.get("household_name", data["household_id"])),
            units=float(data["units"]),
            cost=None if data.get("cost") is None else float(data["cost"]),
            note=str(data.get("note", "")),
            submitted_by=str(data.get("submitted_by", "Unknown")),
            user_id=data.get("user_id"),
            token=str(data.get("token", "")),
            status=str(data.get("status", STATUS_LOADED)),
            loaded_by=data.get("loaded_by"),
            loaded_at=data.get("loaded_at"),
        )


class PrepaidPowerEngine:
    """Stateful calculation engine for 2-household prepaid power tracking."""

    def __init__(
        self,
        household_1_name: str,
        household_2_name: str,
        household_1_initial_units: float = 0.0,
        household_2_initial_units: float = 0.0,
        currency: str = "R",
        low_balance_threshold: float = 50.0,
    ) -> None:
        self.currency = currency
        self.low_balance_threshold = float(low_balance_threshold)
        self.households: dict[str, HouseholdState] = {
            HOUSEHOLD_1_ID: HouseholdState(
                household_id=HOUSEHOLD_1_ID,
                name=household_1_name,
                remaining_units=float(household_1_initial_units),
            ),
            HOUSEHOLD_2_ID: HouseholdState(
                household_id=HOUSEHOLD_2_ID,
                name=household_2_name,
                remaining_units=float(household_2_initial_units),
            ),
        }
        self.purchases: list[PurchaseRecord] = []
        self.last_calibration: dict[str, Any] | None = None

    def update_config(
        self,
        household_1_name: str,
        household_2_name: str,
        currency: str,
        low_balance_threshold: float,
    ) -> None:
        """Update configurable labels/thresholds without losing accumulated data."""
        self.households[HOUSEHOLD_1_ID].name = household_1_name
        self.households[HOUSEHOLD_2_ID].name = household_2_name
        self.currency = currency
        self.low_balance_threshold = float(low_balance_threshold)

    def _ensure_month(self, hh: HouseholdState, now: datetime) -> bool:
        """Roll over monthly_kwh when entering a new calendar month."""
        month_key = now.strftime("%Y-%m")
        if not hh.current_month:
            hh.current_month = month_key
            return False
        if hh.current_month != month_key:
            hh.monthly_history[hh.current_month] = round(hh.monthly_kwh, 2)
            if len(hh.monthly_history) > 24:
                oldest_keys = sorted(hh.monthly_history.keys())[:-24]
                for key in oldest_keys:
                    hh.monthly_history.pop(key, None)
            hh.monthly_kwh = 0.0
            hh.current_month = month_key
            return True
        return False

    def check_month_rollover(self, now: datetime) -> bool:
        """Check and perform monthly rollover for all households."""
        changed = False
        for hh in self.households.values():
            if self._ensure_month(hh, now):
                changed = True
        return changed

    def ingest_power(
        self,
        household_id: str,
        power_w: float | None,
        now: datetime,
    ) -> float:
        """Integrate power (W) using Left Riemann Sum and deduct kWh from remaining units."""
        if household_id not in self.households:
            raise ValueError(f"Unknown household_id: {household_id}")

        hh = self.households[household_id]
        self._ensure_month(hh, now)
        now_ts = now.timestamp()
        delta_kwh = 0.0

        if hh.last_power_w is not None and hh.last_update_ts is not None:
            dt_seconds = now_ts - hh.last_update_ts
            if 0 < dt_seconds <= MAX_INTEGRATION_GAP_SECONDS and hh.last_power_w > 0:
                delta_kwh = (hh.last_power_w / 1000.0) * (dt_seconds / 3600.0)
                hh.total_kwh += delta_kwh
                hh.monthly_kwh += delta_kwh
                hh.since_calibration_kwh += delta_kwh
                hh.remaining_units -= delta_kwh

        if power_w is None or power_w < 0:
            hh.last_power_w = None
            hh.last_update_ts = now_ts
        else:
            hh.last_power_w = float(power_w)
            hh.last_update_ts = now_ts

        return delta_kwh

    def record_purchase(
        self,
        household_id: str,
        units: float,
        now: datetime,
        cost: float | None = None,
        note: str = "",
        token: str = "",
        status: str = STATUS_LOADED,
        submitted_by: str = "System",
        user_id: str | None = None,
    ) -> PurchaseRecord:
        """Record a prepaid voucher either as 'pending' (awaiting meter entry) or 'loaded'."""
        if household_id not in self.households:
            raise ValueError(f"Unknown household_id: {household_id}")
        if units <= 0:
            raise ValueError("Purchased units must be greater than 0")
        if cost is not None and cost < 0:
            raise ValueError("Cost cannot be negative")
        if status not in VOUCHER_STATUSES:
            raise ValueError(f"Invalid status: {status}")

        hh = self.households[household_id]
        self._ensure_month(hh, now)

        units_val = float(units)
        cost_val = None if cost is None else float(cost)
        iso_now = now.isoformat(timespec="seconds")

        loaded_by: str | None = None
        loaded_at: str | None = None

        if status == STATUS_LOADED:
            hh.remaining_units += units_val
            hh.purchased_total_kwh += units_val
            if cost_val is not None:
                hh.purchased_total_cost += cost_val
            loaded_by = submitted_by
            loaded_at = iso_now

        record = PurchaseRecord(
            id=uuid.uuid4().hex[:10],
            timestamp=iso_now,
            household_id=household_id,
            household_name=hh.name,
            units=round(units_val, 2),
            cost=None if cost_val is None else round(cost_val, 2),
            note=note.strip(),
            submitted_by=submitted_by,
            user_id=user_id,
            token=normalize_voucher_token(token),
            status=status,
            loaded_by=loaded_by,
            loaded_at=loaded_at,
        )
        self.purchases.insert(0, record)
        if len(self.purchases) > MAX_LEDGER_ENTRIES:
            self.purchases = self.purchases[:MAX_LEDGER_ENTRIES]

        return record

    def mark_voucher_loaded(
        self,
        purchase_id: str,
        now: datetime,
        loaded_by: str = "System",
    ) -> PurchaseRecord:
        """Mark a pending voucher as loaded on the physical meter and credit units."""
        for rec in self.purchases:
            if rec.id == purchase_id:
                if rec.status == STATUS_LOADED:
                    raise ValueError(f"Voucher {purchase_id} is already marked loaded")
                hh = self.households.get(rec.household_id)
                if hh is None:
                    raise ValueError(f"Unknown household_id: {rec.household_id}")
                self._ensure_month(hh, now)
                hh.remaining_units += rec.units
                hh.purchased_total_kwh += rec.units
                if rec.cost is not None:
                    hh.purchased_total_cost += rec.cost
                rec.status = STATUS_LOADED
                rec.loaded_by = loaded_by
                rec.loaded_at = now.isoformat(timespec="seconds")
                return rec
        raise ValueError(f"Purchase ID not found: {purchase_id}")

    def delete_purchase(self, purchase_id: str) -> PurchaseRecord:
        """Undo/cancel a purchase record by ID. Only reverses balance if already loaded."""
        for idx, rec in enumerate(self.purchases):
            if rec.id == purchase_id:
                removed = self.purchases.pop(idx)
                if removed.status == STATUS_LOADED:
                    hh = self.households.get(removed.household_id)
                    if hh is not None:
                        hh.remaining_units -= removed.units
                        hh.purchased_total_kwh = max(
                            0.0, hh.purchased_total_kwh - removed.units
                        )
                        if removed.cost is not None:
                            hh.purchased_total_cost = max(
                                0.0, hh.purchased_total_cost - removed.cost
                            )
                return removed
        raise ValueError(f"Purchase ID not found: {purchase_id}")

    def get_pending_vouchers(self) -> list[PurchaseRecord]:
        """Return all vouchers awaiting physical entry on the prepaid meter."""
        return [p for p in self.purchases if p.status == STATUS_PENDING]

    def set_balance(
        self,
        household_id: str,
        units: float,
        now: datetime,
    ) -> float:
        """Manually set a household's remaining units balance."""
        if household_id not in self.households:
            raise ValueError(f"Unknown household_id: {household_id}")
        hh = self.households[household_id]
        self._ensure_month(hh, now)
        hh.remaining_units = float(units)
        return hh.remaining_units

    def calibrate_meter(
        self,
        actual_meter_units: float,
        now: datetime,
        split_mode: str = SPLIT_MODE_PROPORTIONAL,
        submitted_by: str = "System",
    ) -> dict[str, Any]:
        """Reconcile combined remaining units against the physical prepaid meter."""
        if actual_meter_units < 0:
            raise ValueError("Actual meter units cannot be negative")

        h1 = self.households[HOUSEHOLD_1_ID]
        h2 = self.households[HOUSEHOLD_2_ID]
        self._ensure_month(h1, now)
        self._ensure_month(h2, now)

        tracked_combined = h1.remaining_units + h2.remaining_units
        drift = float(actual_meter_units) - tracked_combined

        if split_mode == SPLIT_MODE_PROPORTIONAL:
            usage_sum = h1.since_calibration_kwh + h2.since_calibration_kwh
            if usage_sum > 0:
                w1 = h1.since_calibration_kwh / usage_sum
                w2 = h2.since_calibration_kwh / usage_sum
            else:
                w1 = 0.5
                w2 = 0.5
        elif split_mode == SPLIT_MODE_EQUAL:
            w1 = 0.5
            w2 = 0.5
        else:
            raise ValueError(f"Invalid split_mode: {split_mode}")

        adj1 = drift * w1
        adj2 = drift * w2
        h1.remaining_units += adj1
        h2.remaining_units += adj2
        h1.since_calibration_kwh = 0.0
        h2.since_calibration_kwh = 0.0

        summary = {
            "timestamp": now.isoformat(timespec="seconds"),
            "actual_meter_units": round(float(actual_meter_units), 2),
            "previous_combined_units": round(tracked_combined, 2),
            "drift_units": round(drift, 2),
            "split_mode": split_mode,
            "adjustments": {
                HOUSEHOLD_1_ID: round(adj1, 2),
                HOUSEHOLD_2_ID: round(adj2, 2),
            },
            "submitted_by": submitted_by,
        }
        self.last_calibration = summary
        return summary

    @property
    def combined_remaining_units(self) -> float:
        return sum(hh.remaining_units for hh in self.households.values())

    def get_next_to_pay(self) -> dict[str, Any]:
        """Return who is closest to zero (lowest remaining units) and must pay next."""
        h1 = self.households[HOUSEHOLD_1_ID]
        h2 = self.households[HOUSEHOLD_2_ID]
        diff = h1.remaining_units - h2.remaining_units

        if abs(diff) < 0.01:
            return {
                "next_household_id": None,
                "next_household_name": "Even",
                "difference_kwh": 0.0,
            }
        if diff < 0:
            return {
                "next_household_id": h1.household_id,
                "next_household_name": h1.name,
                "difference_kwh": round(abs(diff), 2),
            }
        return {
            "next_household_id": h2.household_id,
            "next_household_name": h2.name,
            "difference_kwh": round(abs(diff), 2),
        }

    def estimate_days_remaining(self, now: datetime) -> float | None:
        """Estimate days until combined balance reaches 0 based on current month usage."""
        combined = self.combined_remaining_units
        if combined <= 0:
            return 0.0

        total_monthly = sum(hh.monthly_kwh for hh in self.households.values())
        if total_monthly <= 0.01:
            return None

        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        elapsed_days = max((now - month_start).total_seconds() / 86400.0, 1.0 / 24.0)
        daily_rate = total_monthly / elapsed_days
        if daily_rate <= 0:
            return None
        return round(combined / daily_rate, 1)

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "households": {
                hid: hh.to_dict() for hid, hh in self.households.items()
            },
            "purchases": [p.to_dict() for p in self.purchases],
            "last_calibration": self.last_calibration,
        }

    def reset_integration_anchors(self) -> None:
        """Clear last power/timestamp anchors so startup never integrates across downtime."""
        for hh in self.households.values():
            hh.last_power_w = None
            hh.last_update_ts = None

    def load_storage_dict(self, data: dict[str, Any] | None) -> None:
        if not data:
            return
        stored_hh = data.get("households", {})
        for hid in HOUSEHOLD_IDS:
            if hid in stored_hh:
                loaded = HouseholdState.from_dict(stored_hh[hid])
                loaded.name = self.households[hid].name
                self.households[hid] = loaded
        self.purchases = [
            PurchaseRecord.from_dict(item) for item in data.get("purchases", [])
        ]
        self.last_calibration = data.get("last_calibration")
        # Never integrate across power outages or HA restarts
        self.reset_integration_anchors()
