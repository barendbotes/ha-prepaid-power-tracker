# Prepaid Power Tracker (Home Assistant Custom Integration)

Track prepaid electricity consumption across **two households** sharing a single main prepaid meter (100% covered by two sub-meters, such as `PSF-B67-GL` / SonoffLAN DIN-rail smart meters), record unit purchases via a built-in dashboard form, and automatically see **who is next to buy electricity**.

## Features

- **Left Riemann Sum `W → kWh` integration** built in (no extra YAML/Riemann helpers needed).
- **Monthly & Lifetime kWh sensors** per household (compatible with Home Assistant's built-in **Energy Dashboard**).
- **Remaining Units balance** per household — automatically decrements as each meter consumes power and increments when purchases are submitted.
- **"Next to Pay" calculation** — highlights whichever household is closest to zero (or negative).
- **Bundled Custom Lovelace Card** (`custom:prepaid-power-tracker-card`) auto-registered by the integration:
  - **Next to Pay** banner with Combined Remaining Units & Estimated Days Left
  - Side-by-side Household summary cards
  - Inline **Record Power Purchase** form (Household, Units/kWh, Cost, Note — auto-records the logged-in HA user)
  - Collapsible **Calibrate to Physical Meter** tool (splits any minor sub-meter drift proportionally or 50/50)
  - **Purchase Ledger** table with **Undo** support
- **Start with 1 meter today:** Household 2's power sensor is optional during initial setup and can be attached anytime under **Configure** without losing history.

---

## Installation

### Option A: Copy via Samba / SSH (Fastest)
1. Copy the folder `custom_components/prepaid_power_tracker` into your Home Assistant `/config/custom_components/` directory.
2. Restart Home Assistant (**Settings → System → Restart**).

### Option B: HACS Custom Repository
1. Push this repository to GitHub.
2. In Home Assistant, open **HACS → ⋮ (top right) → Custom repositories**.
3. Add your GitHub repo URL with category **Integration**, install **Prepaid Power Tracker**, and restart Home Assistant.

---

## Setup in Home Assistant

1. Go to **Settings → Devices & Services → Add Integration → Prepaid Power Tracker**.
2. Enter:
   - **Household 1 Name** & **Power Sensor (W)** (e.g., `sensor.living_room_smartmeter1_sonoff_10017793e2_power`)
   - **Household 2 Name** & **Power Sensor (W)** *(optional — add later under Configure once SmartMeter2 is installed)*
   - Optional starting units (kWh), currency symbol (`R`), and low-balance alert threshold (`50` kWh).
3. Add the bundled card to any dashboard (e.g., your **Smart Meter** dashboard):

```yaml
type: custom:prepaid-power-tracker-card
title: Prepaid Electricity
```

*(Refresh your browser once with `Ctrl+F5` after restarting Home Assistant so the auto-registered card loads.)*

---

## Services

- `prepaid_power_tracker.record_purchase` — Credit units (`kWh`), optional `cost`, and `note` to `household_1` or `household_2`.
- `prepaid_power_tracker.delete_purchase` — Undo a purchase by `purchase_id`.
- `prepaid_power_tracker.calibrate_meter` — Sync combined balance to `actual_meter_units` (`proportional` or `equal` drift split).
- `prepaid_power_tracker.set_balance` — Manually set a household's remaining units.

---

## Running Unit Tests Locally

```powershell
uv run --with pytest pytest
```
