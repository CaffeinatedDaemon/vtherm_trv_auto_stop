/**
 * VTherm TRV Guard - widget for the Versatile Thermostat dashboard.
 *
 * Plain ES module, no build step. It registers one `thermostat_widget`
 * contribution through the registry the dashboard puts on
 * `globalThis.VThermUiPluginRegistry` (the same contract the
 * `@vtherm/dashboard-sdk` package wraps).
 *
 * The widget reads only the two entities the integration attaches to the
 * thermostat's device (translation keys `holding` and `guard_enabled`, platform
 * `vtherm_trv`) and calls one service: switch.turn_on / switch.turn_off on the
 * guard switch. It explains why the dashboard says "control withdrawn by a
 * plugin" while the room is held.
 */

const PLUGIN_ID = "vtherm_trv";
const PLATFORM = "vtherm_trv";
const VTHERM_DOMAIN = "versatile_thermostat";
const REGISTRY_KEY = "VThermUiPluginRegistry";
const WIDGET_TAG = "vtherm-trv-guard-widget";

// ---------------------------------------------------------------------------
// Translations (shape of the SDK's defineTranslations result)
// ---------------------------------------------------------------------------

const en = {
  "widget.title": "TRV guard",
  "widget.enabled": "Guard enabled",
  "widget.room": "Room",
  "widget.target": "Target",
  "widget.hold_from": "Holds from",
  "widget.release_below": "Resumes below",
  "widget.trvs": "TRVs",
  "widget.unknown": "—",
  "state.holding": "Holding",
  "state.watching": "Watching",
  "state.off": "Off",
  "reason.at_target": "Room at target: TRVs parked, not calling the boiler",
  "reason.below_target": "Below target: TRVs heating normally",
  "reason.disabled": "Guard turned off for this room",
  "reason.not_heating": "Thermostat is off",
  "reason.vtherm_not_heating": "Thermostat off (window, safety or central mode)",
  "reason.no_temperature": "No room temperature: VTherm in control",
  "reason.other_inhibition": "Held by another plugin",
  "reason.unknown": "Waiting for the first evaluation",
};

function defineTranslations(english) {
  const warnings = [];
  let language = "en";
  const resolve = (_lang, key, params = {}) => {
    const text = english[key];
    if (text === undefined) {
      warnings.push({ code: "missing_key", language: "en", key });
      return key;
    }
    return text.replace(/\{(\w+)\}/g, (m, name) =>
      params[name] === undefined ? m : String(params[name]),
    );
  };
  return {
    english,
    catalogs: {},
    t: (key, params) => resolve(language, key, params),
    get language() {
      return language;
    },
    async setLanguage(lang) {
      language = lang;
    },
    resolve,
    get warnings() {
      return warnings;
    },
  };
}

const translations = defineTranslations(en);
const t = (key, params) => translations.t(key, params);

// ---------------------------------------------------------------------------
// Data
// ---------------------------------------------------------------------------

/** The guard entities on the device of the thermostat (config entry id). */
function guardEntities(hass, thermostatId) {
  const devices = hass?.devices;
  const entities = hass?.entities;
  if (!devices || !entities || !thermostatId) return undefined;
  const device = Object.values(devices).find((d) =>
    (d.identifiers ?? []).some((i) => i[0] === VTHERM_DOMAIN && i[1] === thermostatId),
  );
  if (!device) return undefined;
  let holding;
  let enabled;
  for (const e of Object.values(entities)) {
    if (e.device_id !== device.id || e.platform !== PLATFORM) continue;
    if (e.translation_key === "holding") holding = e.entity_id;
    else if (e.translation_key === "guard_enabled") enabled = e.entity_id;
  }
  return holding || enabled ? { holding, enabled } : undefined;
}

function num(value) {
  const n = typeof value === "string" ? Number(value) : value;
  return typeof n === "number" && Number.isFinite(n) ? n : undefined;
}

function fmtTemp(value) {
  const n = num(value);
  return n === undefined ? t("widget.unknown") : `${n.toFixed(1)} °C`;
}

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

// ---------------------------------------------------------------------------
// Widget
// ---------------------------------------------------------------------------

class TrvGuardWidget extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = undefined;
    this._thermostatId = "";
    this._lastKey = "";
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }
  get hass() {
    return this._hass;
  }
  set thermostatId(id) {
    this._thermostatId = id;
    this._render();
  }
  get thermostatId() {
    return this._thermostatId;
  }
  set language(lang) {
    translations.setLanguage(lang);
  }
  set narrow(_value) {}

  _render() {
    const hass = this._hass;
    const ids = hass ? guardEntities(hass, this._thermostatId) : undefined;
    if (!ids) {
      if (this._lastKey !== "none") {
        this.shadowRoot.innerHTML = "";
        this._lastKey = "none";
      }
      return;
    }
    const holdingState = ids.holding ? hass.states[ids.holding] : undefined;
    const enabledState = ids.enabled ? hass.states[ids.enabled] : undefined;
    const a = holdingState?.attributes ?? {};
    const holding = holdingState?.state === "on";
    const enabled = enabledState?.state === "on";

    // Re-render only when something shown changed: hass updates on every state change.
    const key = JSON.stringify([holdingState?.state, enabledState?.state, a]);
    if (key === this._lastKey) return;
    this._lastKey = key;

    const reason = typeof a.reason === "string" ? a.reason : "unknown";
    const reasonText = en[`reason.${reason}`] !== undefined ? t(`reason.${reason}`) : reason;
    const badge = holding ? "holding" : enabled ? "watching" : "off";
    const trvs = Array.isArray(a.trv_entities) ? a.trv_entities : [];
    const trvNames = trvs
      .map((id) => hass.states[id]?.attributes?.friendly_name ?? id)
      .join(", ");

    const row = (label, value) =>
      `<div class="row"><span>${escapeHtml(label)}</span><span class="value">${escapeHtml(value)}</span></div>`;

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; padding: 12px; color: var(--primary-text-color); }
        .header { display: flex; align-items: center; justify-content: space-between; font-weight: 500; }
        .badge { font-size: 0.75rem; padding: 2px 8px; border-radius: 10px;
                 background: var(--secondary-background-color); }
        .badge.holding { background: var(--success-color, #43a047); color: #fff; }
        .badge.off { opacity: 0.6; }
        .reason { font-size: 0.875rem; margin: 6px 0 4px; color: var(--secondary-text-color); }
        .row { display: flex; justify-content: space-between; gap: 8px; font-size: 0.875rem; margin-top: 4px; }
        .value { font-variant-numeric: tabular-nums; text-align: right; }
        .toggle { display: flex; align-items: center; justify-content: space-between;
                  font-size: 0.875rem; margin-top: 8px; }
      </style>
      <div class="header">
        <span>${escapeHtml(t("widget.title"))}</span>
        <span class="badge ${badge}">${escapeHtml(t(`state.${badge}`))}</span>
      </div>
      <div class="reason">${escapeHtml(reasonText)}</div>
      ${row(t("widget.room"), fmtTemp(a.room_temperature))}
      ${row(t("widget.target"), fmtTemp(a.target_temperature))}
      ${holding
        ? row(t("widget.release_below"), fmtTemp(a.release_below))
        : row(t("widget.hold_from"), fmtTemp(a.hold_from))}
      ${trvNames ? row(t("widget.trvs"), trvNames) : ""}
      ${ids.enabled ? `<div class="toggle"><span>${escapeHtml(t("widget.enabled"))}</span><ha-switch></ha-switch></div>` : ""}
    `;

    const sw = this.shadowRoot.querySelector("ha-switch");
    if (sw) {
      sw.checked = enabled;
      sw.disabled = enabledState === undefined || enabledState.state === "unavailable";
      sw.addEventListener("change", () => {
        hass.callService("switch", sw.checked ? "turn_on" : "turn_off", {
          entity_id: ids.enabled,
        });
      });
    }
  }
}

if (customElements.get(WIDGET_TAG) === undefined) {
  customElements.define(WIDGET_TAG, TrvGuardWidget);
}

// ---------------------------------------------------------------------------
// Registration
// ---------------------------------------------------------------------------

const registry = globalThis[REGISTRY_KEY];
if (registry === undefined) {
  console.warn(
    "vtherm_trv: the Versatile Thermostat dashboard registry is missing; widget not registered",
  );
} else {
  registry.register({
    id: PLUGIN_ID,
    translations,
    contributions: {
      thermostat_widget: [
        {
          id: `${PLUGIN_ID}.widget.guard`,
          component: WIDGET_TAG,
          size: { columns: 1, rows: 2 },
          visible: ({ hass, thermostatId }) => guardEntities(hass, thermostatId) !== undefined,
        },
      ],
    },
  });
}
