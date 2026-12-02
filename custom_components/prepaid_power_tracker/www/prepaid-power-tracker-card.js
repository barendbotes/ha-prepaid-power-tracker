/**
 * Prepaid Power Tracker - Bundled Home Assistant Lovelace Card
 * Usage in Lovelace YAML:
 *   type: custom:prepaid-power-tracker-card
 *   entity: sensor.prepaid_power_tracker_next_to_pay   # optional (auto-detected)
 *   title: Prepaid Electricity                         # optional
 */

const CARD_TAG = "prepaid-power-tracker-card";
const DEFAULT_ENTITY = "sensor.prepaid_power_tracker_next_to_pay";

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatNumber(num, decimals = 2) {
  if (num === null || num === undefined || Number.isNaN(Number(num))) {
    return "—";
  }
  return Number(num).toFixed(decimals);
}

function formatDate(isoString) {
  if (!isoString) return "—";
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

class PrepaidPowerTrackerCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._initialized = false;
    this._busy = false;
    this._statusMsg = "";
    this._statusType = "";
    this._showCalibrate = false;
  }

  setConfig(config) {
    this._config = {
      entity: config.entity || DEFAULT_ENTITY,
      title: config.title || "Prepaid Power Tracker",
      ...config,
    };
    if (this._initialized) {
      this._updateView();
    }
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._initialized) {
      this._buildDom();
      this._initialized = true;
    }
    this._updateView();
  }

  getCardSize() {
    return 8;
  }

  static getStubConfig() {
    return {
      entity: DEFAULT_ENTITY,
      title: "Prepaid Power Tracker",
    };
  }

  _getStateObj() {
    if (!this._hass) return null;
    const configured = this._hass.states[this._config.entity];
    if (configured) return configured;

    // Fallback: auto-detect any Next to Pay sensor from this integration
    for (const [eid, st] of Object.entries(this._hass.states)) {
      if (
        eid.startsWith("sensor.") &&
        st?.attributes?.households &&
        "next_household_id" in st.attributes
      ) {
        return st;
      }
    }
    return null;
  }

  _buildDom() {
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
        }
        ha-card {
          padding: 16px;
          color: var(--primary-text-color);
          font-family: var(--paper-font-body1_-_font-family, inherit);
        }
        .header {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          margin-bottom: 14px;
        }
        .title {
          font-size: 1.15rem;
          font-weight: 600;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .badge-low {
          background: var(--error-color, #db4437);
          color: #fff;
          font-size: 0.72rem;
          font-weight: 700;
          padding: 3px 8px;
          border-radius: 999px;
          text-transform: uppercase;
          letter-spacing: 0.04em;
        }
        .banner {
          border-radius: 12px;
          padding: 14px 16px;
          margin-bottom: 14px;
          background: var(--secondary-background-color, rgba(127,127,127,0.1));
          border-left: 4px solid var(--primary-color, #03a9f4);
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          align-items: center;
          gap: 12px;
        }
        .banner.low {
          border-left-color: var(--error-color, #db4437);
          background: rgba(219, 68, 55, 0.12);
        }
        .banner-main .label {
          font-size: 0.78rem;
          text-transform: uppercase;
          letter-spacing: 0.05em;
          color: var(--secondary-text-color);
        }
        .banner-main .value {
          font-size: 1.35rem;
          font-weight: 700;
          margin-top: 2px;
        }
        .banner-main .sub {
          font-size: 0.82rem;
          color: var(--secondary-text-color);
          margin-top: 2px;
        }
        .banner-stats {
          display: flex;
          gap: 16px;
          text-align: right;
        }
        .stat-val {
          font-size: 1.1rem;
          font-weight: 600;
        }
        .stat-lbl {
          font-size: 0.75rem;
          color: var(--secondary-text-color);
        }
        .grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
          gap: 12px;
          margin-bottom: 16px;
        }
        .hh-card {
          border-radius: 12px;
          padding: 12px 14px;
          background: var(--secondary-background-color, rgba(127,127,127,0.08));
          border: 1px solid var(--divider-color, rgba(127,127,127,0.2));
        }
        .hh-card.next {
          border-color: var(--warning-color, #ffa600);
        }
        .hh-top {
          display: flex;
          justify-content: space-between;
          align-items: center;
          gap: 6px;
          margin-bottom: 6px;
        }
        .hh-name {
          font-weight: 600;
          font-size: 0.98rem;
        }
        .pill-next {
          font-size: 0.68rem;
          font-weight: 700;
          padding: 2px 7px;
          border-radius: 999px;
          background: var(--warning-color, #ffa600);
          color: #111;
          text-transform: uppercase;
        }
        .hh-units {
          font-size: 1.45rem;
          font-weight: 700;
          margin: 4px 0 8px 0;
        }
        .hh-units.negative {
          color: var(--error-color, #db4437);
        }
        .hh-meta {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 4px 10px;
          font-size: 0.8rem;
          color: var(--secondary-text-color);
        }
        .section {
          border-top: 1px solid var(--divider-color, rgba(127,127,127,0.2));
          padding-top: 14px;
          margin-top: 14px;
        }
        .section-title {
          font-size: 0.92rem;
          font-weight: 600;
          margin-bottom: 10px;
          display: flex;
          justify-content: space-between;
          align-items: center;
        }
        .form-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
          gap: 10px;
          margin-bottom: 10px;
        }
        .field label {
          display: block;
          font-size: 0.75rem;
          color: var(--secondary-text-color);
          margin-bottom: 4px;
        }
        .field input,
        .field select {
          width: 100%;
          box-sizing: border-box;
          padding: 8px 10px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(127,127,127,0.35));
          background: var(--card-background-color, #fff);
          color: var(--primary-text-color);
          font-size: 0.9rem;
        }
        .actions {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 10px;
        }
        button {
          cursor: pointer;
          border: none;
          border-radius: 8px;
          padding: 9px 14px;
          font-size: 0.88rem;
          font-weight: 600;
        }
        button.primary {
          background: var(--primary-color, #03a9f4);
          color: #fff;
        }
        button.secondary {
          background: var(--secondary-background-color, rgba(127,127,127,0.18));
          color: var(--primary-text-color);
        }
        button.link-btn {
          background: transparent;
          color: var(--primary-color, #03a9f4);
          padding: 4px 6px;
          font-size: 0.8rem;
        }
        button.undo-btn {
          background: transparent;
          color: var(--error-color, #db4437);
          padding: 2px 6px;
          font-size: 0.76rem;
        }
        button:disabled {
          opacity: 0.55;
          cursor: not-allowed;
        }
        .status {
          font-size: 0.82rem;
          margin-top: 8px;
          min-height: 1.1em;
        }
        .status.ok {
          color: var(--success-color, #4caf50);
        }
        .status.err {
          color: var(--error-color, #db4437);
        }
        .cal-box {
          display: none;
          margin-top: 10px;
          padding: 12px;
          border-radius: 10px;
          background: var(--secondary-background-color, rgba(127,127,127,0.08));
        }
        .cal-box.open {
          display: block;
        }
        .table-wrap {
          overflow-x: auto;
        }
        table {
          width: 100%;
          border-collapse: collapse;
          font-size: 0.82rem;
        }
        th, td {
          text-align: left;
          padding: 7px 6px;
          border-bottom: 1px solid var(--divider-color, rgba(127,127,127,0.15));
          white-space: nowrap;
        }
        th {
          color: var(--secondary-text-color);
          font-weight: 600;
          font-size: 0.74rem;
          text-transform: uppercase;
        }
        td.note-cell {
          white-space: normal;
          max-width: 160px;
        }
        .empty {
          font-size: 0.84rem;
          color: var(--secondary-text-color);
          padding: 8px 0;
        }
      </style>
      <ha-card>
        <div class="header">
          <div class="title">
            <ha-icon icon="mdi:flash"></ha-icon>
            <span id="card-title"></span>
          </div>
          <span id="low-badge" class="badge-low" style="display:none;">Low Balance</span>
        </div>

        <div id="missing-msg" class="empty" style="display:none;"></div>

        <div id="main-content">
          <div id="banner" class="banner">
            <div class="banner-main">
              <div class="label">Next to Purchase Electricity</div>
              <div id="next-name" class="value">—</div>
              <div id="next-sub" class="sub"></div>
            </div>
            <div class="banner-stats">
              <div>
                <div id="combined-val" class="stat-val">—</div>
                <div class="stat-lbl">Combined kWh</div>
              </div>
              <div>
                <div id="days-val" class="stat-val">—</div>
                <div class="stat-lbl">Est. Days Left</div>
              </div>
            </div>
          </div>

          <div id="hh-grid" class="grid"></div>

          <div class="section">
            <div class="section-title">
              <span>Record Power Purchase</span>
              <button type="button" id="toggle-cal-btn" class="link-btn">Calibrate Meter</button>
            </div>
            <form id="purchase-form">
              <div class="form-grid">
                <div class="field">
                  <label for="f-household">Household</label>
                  <select id="f-household" required>
                    <option value="household_1">Household 1</option>
                    <option value="household_2">Household 2</option>
                  </select>
                </div>
                <div class="field">
                  <label for="f-units">Units Purchased (kWh)</label>
                  <input id="f-units" type="number" step="0.01" min="0.01" placeholder="e.g. 250.5" required />
                </div>
                <div class="field">
                  <label for="f-cost" id="f-cost-label">Cost (R)</label>
                  <input id="f-cost" type="number" step="0.01" min="0" placeholder="Optional" />
                </div>
                <div class="field">
                  <label for="f-note">Note / Voucher</label>
                  <input id="f-note" type="text" placeholder="Optional reference" />
                </div>
              </div>
              <div class="actions">
                <button type="submit" id="submit-btn" class="primary">Record Purchase</button>
              </div>
              <div id="form-status" class="status"></div>
            </form>

            <div id="cal-box" class="cal-box">
              <div class="form-grid">
                <div class="field">
                  <label for="c-actual">Physical Prepaid Meter Reading (kWh)</label>
                  <input id="c-actual" type="number" step="0.01" min="0" placeholder="e.g. 142.8" />
                </div>
                <div class="field">
                  <label for="c-split">Split Drift</label>
                  <select id="c-split">
                    <option value="proportional">Proportional to usage</option>
                    <option value="equal">Equal (50/50)</option>
                  </select>
                </div>
              </div>
              <div class="actions">
                <button type="button" id="cal-submit-btn" class="secondary">Sync to Physical Meter</button>
              </div>
            </div>
          </div>

          <div class="section">
            <div class="section-title">
              <span>Purchase Ledger</span>
            </div>
            <div id="ledger-container"></div>
          </div>
        </div>
      </ha-card>
    `;

    this.shadowRoot
      .getElementById("purchase-form")
      .addEventListener("submit", (ev) => this._handlePurchaseSubmit(ev));

    this.shadowRoot
      .getElementById("toggle-cal-btn")
      .addEventListener("click", () => {
        this._showCalibrate = !this._showCalibrate;
        this.shadowRoot
          .getElementById("cal-box")
          .classList.toggle("open", this._showCalibrate);
      });

    this.shadowRoot
      .getElementById("cal-submit-btn")
      .addEventListener("click", () => this._handleCalibrate());
  }

  _setStatus(msg, type = "") {
    this._statusMsg = msg;
    this._statusType = type;
    const el = this.shadowRoot?.getElementById("form-status");
    if (el) {
      el.textContent = msg;
      el.className = `status ${type}`;
    }
  }

  async _handlePurchaseSubmit(ev) {
    ev.preventDefault();
    if (!this._hass || this._busy) return;

    const household = this.shadowRoot.getElementById("f-household").value;
    const unitsRaw = this.shadowRoot.getElementById("f-units").value;
    const costRaw = this.shadowRoot.getElementById("f-cost").value;
    const note = this.shadowRoot.getElementById("f-note").value.trim();

    const units = parseFloat(unitsRaw);
    if (!units || units <= 0) {
      this._setStatus("Enter a valid number of units (> 0).", "err");
      return;
    }

    const payload = { household, units };
    if (costRaw !== "" && !Number.isNaN(parseFloat(costRaw))) {
      payload.cost = parseFloat(costRaw);
    }
    if (note) {
      payload.note = note;
    }

    this._busy = true;
    this.shadowRoot.getElementById("submit-btn").disabled = true;
    this._setStatus("Recording purchase…");

    try {
      await this._hass.callService(
        "prepaid_power_tracker",
        "record_purchase",
        payload
      );
      this.shadowRoot.getElementById("f-units").value = "";
      this.shadowRoot.getElementById("f-cost").value = "";
      this.shadowRoot.getElementById("f-note").value = "";
      this._setStatus(`Recorded +${formatNumber(units, 2)} kWh.`, "ok");
    } catch (err) {
      this._setStatus(`Failed: ${err?.message || err}`, "err");
    } finally {
      this._busy = false;
      this.shadowRoot.getElementById("submit-btn").disabled = false;
    }
  }

  async _handleCalibrate() {
    if (!this._hass || this._busy) return;
    const actualRaw = this.shadowRoot.getElementById("c-actual").value;
    const splitMode = this.shadowRoot.getElementById("c-split").value;
    const actual = parseFloat(actualRaw);
    if (Number.isNaN(actual) || actual < 0) {
      this._setStatus("Enter a valid physical meter reading (>= 0).", "err");
      return;
    }

    this._busy = true;
    this._setStatus("Calibrating balances…");
    try {
      await this._hass.callService("prepaid_power_tracker", "calibrate_meter", {
        actual_meter_units: actual,
        split_mode: splitMode,
      });
      this.shadowRoot.getElementById("c-actual").value = "";
      this._showCalibrate = false;
      this.shadowRoot.getElementById("cal-box").classList.remove("open");
      this._setStatus(`Calibrated to ${formatNumber(actual, 2)} kWh.`, "ok");
    } catch (err) {
      this._setStatus(`Calibration failed: ${err?.message || err}`, "err");
    } finally {
      this._busy = false;
    }
  }

  async _handleDeletePurchase(purchaseId) {
    if (!this._hass || this._busy) return;
    if (!window.confirm("Undo this purchase and reverse its units?")) return;

    this._busy = true;
    try {
      await this._hass.callService("prepaid_power_tracker", "delete_purchase", {
        purchase_id: purchaseId,
      });
      this._setStatus("Purchase undone.", "ok");
    } catch (err) {
      this._setStatus(`Undo failed: ${err?.message || err}`, "err");
    } finally {
      this._busy = false;
    }
  }

  _updateView() {
    const root = this.shadowRoot;
    if (!root) return;

    root.getElementById("card-title").textContent =
      this._config.title || "Prepaid Power Tracker";

    const stateObj = this._getStateObj();
    const missingEl = root.getElementById("missing-msg");
    const mainEl = root.getElementById("main-content");

    if (!stateObj) {
      missingEl.style.display = "block";
      missingEl.textContent = `Entity "${this._config.entity}" not found. Configure the Prepaid Power Tracker integration in Settings → Devices & Services.`;
      mainEl.style.display = "none";
      return;
    }

    missingEl.style.display = "none";
    mainEl.style.display = "block";

    const attrs = stateObj.attributes || {};
    const currency = attrs.currency || "R";
    const households = attrs.households || {};
    const nextId = attrs.next_household_id;
    const isLow = Boolean(attrs.is_low_balance);

    root.getElementById("low-badge").style.display = isLow ? "inline-block" : "none";
    root.getElementById("banner").classList.toggle("low", isLow);
    root.getElementById("next-name").textContent = stateObj.state || "—";

    const diff = attrs.difference_kwh;
    root.getElementById("next-sub").textContent =
      nextId && diff !== undefined
        ? `${formatNumber(diff, 2)} kWh closer to zero than the other household`
        : "Both households are currently even";

    root.getElementById("combined-val").textContent = formatNumber(
      attrs.combined_remaining_units,
      2
    );
    root.getElementById("days-val").textContent =
      attrs.estimated_days_remaining !== null &&
      attrs.estimated_days_remaining !== undefined
        ? `${formatNumber(attrs.estimated_days_remaining, 1)} d`
        : "—";

    // Update form dropdown labels without resetting current selection
    const selectEl = root.getElementById("f-household");
    const h1 = households.household_1;
    const h2 = households.household_2;
    if (h1 && selectEl.options[0]) selectEl.options[0].textContent = h1.name;
    if (h2 && selectEl.options[1]) selectEl.options[1].textContent = h2.name;
    root.getElementById("f-cost-label").textContent = `Cost (${currency})`;

    // Render household summary cards
    const hhGrid = root.getElementById("hh-grid");
    hhGrid.innerHTML = ["household_1", "household_2"]
      .map((hid) => {
        const hh = households[hid];
        if (!hh) return "";
        const isNext = nextId === hid;
        const isNeg = Number(hh.remaining_units) < 0;
        const liveW =
          hh.last_power_w !== null && hh.last_power_w !== undefined
            ? `${formatNumber(hh.last_power_w, 0)} W`
            : hh.power_entity
            ? "Unavailable"
            : "No meter linked";
        return `
          <div class="hh-card ${isNext ? "next" : ""}">
            <div class="hh-top">
              <span class="hh-name">${escapeHtml(hh.name)}</span>
              ${isNext ? `<span class="pill-next">Next to pay</span>` : ""}
            </div>
            <div class="hh-units ${isNeg ? "negative" : ""}">
              ${formatNumber(hh.remaining_units, 2)} kWh
            </div>
            <div class="hh-meta">
              <span>This month: <strong>${formatNumber(hh.monthly_kwh, 2)} kWh</strong></span>
              <span>Live: <strong>${escapeHtml(liveW)}</strong></span>
              <span>Bought: <strong>${formatNumber(hh.purchased_total_kwh, 1)} kWh</strong></span>
              <span>Spent: <strong>${escapeHtml(currency)}${formatNumber(hh.purchased_total_cost, 2)}</strong></span>
            </div>
          </div>
        `;
      })
      .join("");

    // Render purchase ledger table
    const purchases = Array.isArray(attrs.recent_purchases)
      ? attrs.recent_purchases
      : [];
    const ledgerEl = root.getElementById("ledger-container");

    if (!purchases.length) {
      ledgerEl.innerHTML = `<div class="empty">No purchases recorded yet. Submit the form above after buying prepaid units.</div>`;
    } else {
      ledgerEl.innerHTML = `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Household</th>
                <th>Units</th>
                <th>Cost</th>
                <th>By</th>
                <th>Note</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              ${purchases
                .slice(0, 15)
                .map(
                  (p) => `
                  <tr>
                    <td>${escapeHtml(formatDate(p.timestamp))}</td>
                    <td>${escapeHtml(p.household_name)}</td>
                    <td><strong>+${formatNumber(p.units, 2)} kWh</strong></td>
                    <td>${
                      p.cost !== null && p.cost !== undefined
                        ? `${escapeHtml(currency)}${formatNumber(p.cost, 2)}`
                        : "—"
                    }</td>
                    <td>${escapeHtml(p.submitted_by)}</td>
                    <td class="note-cell">${escapeHtml(p.note || "—")}</td>
                    <td>
                      <button type="button" class="undo-btn" data-id="${escapeHtml(p.id)}">Undo</button>
                    </td>
                  </tr>
                `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;

      ledgerEl.querySelectorAll(".undo-btn").forEach((btn) => {
        btn.addEventListener("click", () =>
          this._handleDeletePurchase(btn.dataset.id)
        );
      });
    }
  }
}

if (!customElements.get(CARD_TAG)) {
  customElements.define(CARD_TAG, PrepaidPowerTrackerCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === CARD_TAG)) {
  window.customCards.push({
    type: CARD_TAG,
    name: "Prepaid Power Tracker Card",
    description:
      "Track 2-household prepaid electricity balances, record purchases, and see who pays next.",
    preview: true,
  });
}
