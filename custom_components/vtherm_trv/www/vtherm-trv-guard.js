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
  "widget.level": "Level",
  "level.instant": "Instant",
  "level.fast": "Fast",
  "level.medium": "Medium",
  "level.slow": "Slow",
  "widget.unknown": "—",
  "state.holding": "Holding",
  "state.watching": "Watching",
  "state.off": "Off",
  "reason.at_target": "Temperature reached: TRVs parked, not calling the boiler",
  "reason.release_pending": "Temperature reached: heating resumes after the minimum time",
  "reason.confirming": "At target: confirming before parking the TRVs",
  "reason.below_target": "Below target: TRVs heating normally",
  "reason.disabled": "Guard turned off for this room",
  "reason.not_heating": "Thermostat is off",
  "reason.vtherm_not_heating": "Thermostat off (window, safety or central mode)",
  "reason.no_temperature": "No room temperature: VTherm in control",
  "reason.other_inhibition": "Held by another plugin",
  "reason.unknown": "Waiting for the first evaluation",
  "config.title": "TRV guard",
  "config.help":
    "Stops this room's TRVs calling for the boiler once the room has reached its target. Each change applies immediately.",
  "config.status": "Status",
  "config.enabled.label": "Enable TRV guard",
  "config.enabled.helper": "Off hands the TRVs back to the thermostat at once.",
  "config.level.label": "Level",
  "config.level.helper":
    "Instant holds as soon as the room reaches target. Fast, Medium and Slow first confirm the room is warm, and wait 5, 10 or 20 minutes between switches to protect the boiler.",
  "config.stop_margin.label": "Stop margin",
  "config.stop_margin.helper": "Hold once the room reaches target + this.",
  "config.restart_gap.label": "Restart gap",
  "config.restart_gap.helper": "Heat again once the room falls to target − this.",
  "config.trvs": "TRVs of this thermostat",
  "config.release.label": "Release hold",
  "config.release.helper":
    "Hands the thermostat back to VTherm now, whoever placed the hold. Use it if the status says it is held by another plugin.",
  "config.release.button": "Release",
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
  const byKey = {};
  for (const e of Object.values(entities)) {
    if (e.device_id !== device.id || e.platform !== PLATFORM) continue;
    if (typeof e.translation_key === "string") byKey[e.translation_key] = e.entity_id;
  }
  if (!byKey.holding && !byKey.guard_enabled) return undefined;
  return {
    holding: byKey.holding,
    enabled: byKey.guard_enabled,
    level: byKey.level,
    status: byKey.status,
    stopMargin: byKey.stop_margin,
    restartGap: byKey.restart_gap,
    release: byKey.release,
  };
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
    const levelState = ids.level ? hass.states[ids.level] : undefined;
    const key = JSON.stringify([holdingState?.state, enabledState?.state, levelState?.state, a]);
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
      ${levelState && en[`level.${levelState.state}`] !== undefined
        ? row(t("widget.level"), t(`level.${levelState.state}`))
        : ""}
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
// Settings tab (thermostat_config contribution)
// ---------------------------------------------------------------------------

const CONFIG_TAG = "vtherm-trv-guard-config";
const LEVELS = ["instant", "fast", "medium", "slow"];

/** Section badge in the thermostat menu: off, or complete. */
function sectionStatus(hass, thermostatId) {
  const ids = guardEntities(hass, thermostatId);
  if (!ids || !ids.enabled) return undefined;
  return hass.states[ids.enabled]?.state === "on" ? { kind: "complete" } : { kind: "off" };
}

class TrvGuardConfigCard extends HTMLElement {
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
  // Passed by the dashboard to every config section; this card keeps no draft.
  set narrow(_v) {}
  set values(_v) {}
  set centralValues(_v) {}
  set errors(_v) {}
  set draft(_v) {}
  set contributionId(_v) {}

  _call(domain, service, data) {
    this._hass?.callService(domain, service, data);
  }

  _render() {
    const hass = this._hass;
    const ids = hass ? guardEntities(hass, this._thermostatId) : undefined;
    if (!ids) {
      this.shadowRoot.innerHTML = "";
      this._lastKey = "";
      return;
    }
    const st = (id) => (id ? hass.states[id] : undefined);
    const enabled = st(ids.enabled);
    const level = st(ids.level);
    const margin = st(ids.stopMargin);
    const gap = st(ids.restartGap);
    const status = st(ids.status);
    const holding = st(ids.holding);

    // Do not rebuild while the user is typing in a number box.
    const active = this.shadowRoot.activeElement;
    if (active && active.tagName === "INPUT") return;

    const key = JSON.stringify([
      enabled?.state, level?.state, margin?.state, gap?.state, status?.state,
      holding?.attributes,
    ]);
    if (key === this._lastKey) return;
    this._lastKey = key;

    const a = holding?.attributes ?? {};
    const reason = status?.state ?? a.reason ?? "unknown";
    const reasonText = en[`reason.${reason}`] !== undefined ? t(`reason.${reason}`) : reason;
    const trvs = (Array.isArray(a.trv_entities) ? a.trv_entities : [])
      .map((id) => hass.states[id]?.attributes?.friendly_name ?? id)
      .join(", ");
    const field = (label, helper, control) => `
      <div class="field">
        <div class="text">
          <div class="label">${escapeHtml(t(label))}</div>
          <div class="helper">${escapeHtml(t(helper))}</div>
        </div>
        <div class="control">${control}</div>
      </div>`;
    const numberBox = (name, entity, min, max) =>
      entity
        ? `<input type="number" name="${name}" min="${min}" max="${max}" step="0.1"
             value="${escapeHtml(entity.state)}"> <span class="unit">°C</span>`
        : "—";

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; padding: 16px; color: var(--primary-text-color); }
        .help { color: var(--secondary-text-color); font-size: 0.875rem; margin-bottom: 16px; }
        .status { display: flex; justify-content: space-between; gap: 12px; padding: 10px 12px;
                  border-radius: 8px; background: var(--secondary-background-color); margin-bottom: 16px;
                  font-size: 0.9rem; }
        .field { display: flex; justify-content: space-between; align-items: center; gap: 16px;
                 padding: 12px 0; border-top: 1px solid var(--divider-color); }
        .label { font-weight: 500; }
        .helper { color: var(--secondary-text-color); font-size: 0.8rem; margin-top: 2px; }
        .control { flex: none; display: flex; align-items: center; gap: 4px; }
        select, input { font: inherit; color: var(--primary-text-color); padding: 6px 8px;
                        border-radius: 6px; border: 1px solid var(--divider-color);
                        background: var(--card-background-color, var(--primary-background-color)); }
        input { width: 5em; text-align: right; }
        button { font: inherit; padding: 6px 14px; border-radius: 6px; cursor: pointer;
                 border: 1px solid var(--primary-color); color: var(--primary-color);
                 background: transparent; }
        .unit { color: var(--secondary-text-color); }
        .trvs { color: var(--secondary-text-color); font-size: 0.8rem; margin-top: 12px; }
      </style>
      <div class="help">${escapeHtml(t("config.help"))}</div>
      <div class="status"><span>${escapeHtml(t("config.status"))}</span><span>${escapeHtml(reasonText)}</span></div>
      ${field("config.enabled.label", "config.enabled.helper", ids.enabled ? "<ha-switch></ha-switch>" : "—")}
      ${field("config.level.label", "config.level.helper", level
        ? `<select name="level">${LEVELS.map((l) =>
            `<option value="${l}" ${level.state === l ? "selected" : ""}>${escapeHtml(t(`level.${l}`))}</option>`).join("")}</select>`
        : "—")}
      ${field("config.stop_margin.label", "config.stop_margin.helper", numberBox("stop_margin", margin, -1, 1))}
      ${field("config.restart_gap.label", "config.restart_gap.helper", numberBox("restart_gap", gap, 0, 2))}
      ${ids.release && (holding?.state === "on" || reason === "other_inhibition")
        ? field("config.release.label", "config.release.helper",
            `<button name="release">${escapeHtml(t("config.release.button"))}</button>`)
        : ""}
      ${trvs ? `<div class="trvs">${escapeHtml(t("config.trvs"))}: ${escapeHtml(trvs)}</div>` : ""}
    `;

    const sw = this.shadowRoot.querySelector("ha-switch");
    if (sw) {
      sw.checked = enabled?.state === "on";
      sw.addEventListener("change", () =>
        this._call("switch", sw.checked ? "turn_on" : "turn_off", { entity_id: ids.enabled }));
    }
    this.shadowRoot.querySelector("button[name=release]")?.addEventListener("click", () =>
      this._call("button", "press", { entity_id: ids.release }));
    this.shadowRoot.querySelector("select[name=level]")?.addEventListener("change", (ev) =>
      this._call("select", "select_option", { entity_id: ids.level, option: ev.target.value }));
    for (const [name, entityId] of [["stop_margin", ids.stopMargin], ["restart_gap", ids.restartGap]]) {
      const input = this.shadowRoot.querySelector(`input[name=${name}]`);
      input?.addEventListener("change", () => {
        const value = Number(input.value);
        if (Number.isFinite(value)) {
          this._call("number", "set_value", { entity_id: entityId, value });
        }
        input.blur();
      });
    }
  }
}

if (customElements.get(CONFIG_TAG) === undefined) {
  customElements.define(CONFIG_TAG, TrvGuardConfigCard);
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
      thermostat_config: [
        {
          id: `${PLUGIN_ID}.tab.main`,
          title: "config.title",
          icon: "mdi:radiator-off",
          component: CONFIG_TAG,
          group: "core:features",
          save_actions: "component",
          visible: ({ hass, thermostatId }) => guardEntities(hass, thermostatId) !== undefined,
          status: ({ hass, thermostatId }) => sectionStatus(hass, thermostatId),
        },
      ],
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
