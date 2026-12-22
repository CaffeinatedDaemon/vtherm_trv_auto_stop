"""VTherm TRV Guard.

Stops a TRV whose room has reached its target from voting for the central
boiler. Built for over_climate Versatile Thermostats driving heat-only TRVs,
where the auto start/stop plugin cannot help because it stops a device by
switching it off.

One config entry lists the thermostats to guard. Each gets a ``TrvGuard``
(see ``guard.py``), an enable switch and a "holding" binary sensor.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_COMPONENT, EVENT_COMPONENT_LOADED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from vtherm_api import VThermAPI
from vtherm_api.log_collector import get_vtherm_logger

from .const import (
    CONF_PARK_TEMPERATURE,
    CONF_RESTART_GAP,
    CONF_STOP_MARGIN,
    CONF_THERMOSTATS,
    DASHBOARD_DOMAIN,
    DATA_OWNED,
    DATA_STATIC,
    DATA_STORE,
    DATA_UI_PLUGIN,
    DASHBOARD_VERSION,
    DEFAULT_RESTART_GAP,
    DEFAULT_STOP_MARGIN,
    DOMAIN,
    PLATFORMS,
    STATIC_URL,
    STORAGE_KEY,
    STORAGE_VERSION,
    UI_PLUGIN_ID,
)
from .guard import TrvGuard

_LOGGER = get_vtherm_logger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_WWW_DIR = Path(__file__).parent / "www"
_UI_MODULE = "vtherm-trv-guard.js"


def _manifest_version() -> str:
    """Integration version, used to bust the browser cache of the UI module."""
    try:
        manifest = json.loads((Path(__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        return str(manifest["version"])
    except (OSError, KeyError, ValueError):
        return "0"


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Declare the dashboard UI (tab and tile) to the Versatile Thermostat dashboard.

    The dashboard may finish loading after this integration at startup, so when
    it is not loaded yet the declaration waits for it instead of being skipped.
    """
    del config
    if DASHBOARD_DOMAIN in hass.config.components:
        await _async_register_ui_plugin(hass)
        return True

    _LOGGER.debug("vtherm_dashboard not loaded yet: dashboard UI waits for it")

    @callback
    def _component_loaded(event: Event) -> None:
        if event.data.get(ATTR_COMPONENT) == DASHBOARD_DOMAIN:
            hass.async_create_task(
                _async_register_ui_plugin(hass), "vtherm_trv register dashboard UI"
            )

    hass.bus.async_listen(EVENT_COMPONENT_LOADED, _component_loaded)
    return True


async def _async_register_ui_plugin(hass: HomeAssistant) -> None:
    """Serve the UI module and declare it, once per Home Assistant run."""
    data = hass.data.setdefault(DOMAIN, {})
    if data.get(DATA_UI_PLUGIN):
        return
    api = VThermAPI.get_vtherm_api(hass)
    if api is None:
        _LOGGER.warning("Versatile Thermostat API not found: no dashboard UI")
        return
    version = await hass.async_add_executor_job(_manifest_version)
    if not data.get(DATA_STATIC):
        # Home Assistant cannot unregister a static path: register it only once.
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(_WWW_DIR), cache_headers=False)]
        )
        data[DATA_STATIC] = True
    url = f"{STATIC_URL}/{_UI_MODULE}?v={version}"
    try:
        api.register_ui_plugin(UI_PLUGIN_ID, url, DASHBOARD_VERSION, requires=["core"])
    except ValueError as err:
        _LOGGER.warning("Dashboard UI not declared: %s", err)
        return
    data[DATA_UI_PLUGIN] = True
    _LOGGER.info("Dashboard UI declared to vtherm_dashboard: %s", url)


@dataclass
class GuardRuntime:
    """Runtime data of the config entry."""

    store: Store
    owned: set[str]
    guards: dict[str, TrvGuard] = field(default_factory=dict)
    # Disabled guards whose only job is to release a hold left on a thermostat
    # that is no longer configured. They have no entities.
    orphans: list[TrvGuard] = field(default_factory=list)


type TrvGuardConfigEntry = ConfigEntry[GuardRuntime]


def _options(entry: ConfigEntry) -> dict:
    return {**entry.data, **entry.options}


async def _async_owned(hass: HomeAssistant) -> tuple[Store, set[str]]:
    """The set of thermostats this integration holds, shared for the whole HA run.

    Loaded from disk once, then kept in memory, so a reload of the entry (an
    options change) sees the holds placed a moment before. Reading it back from
    disk on each setup lost a hold whose write was still pending, and the guard
    then took its own hold for another plugin's.
    """
    data = hass.data.setdefault(DOMAIN, {})
    if DATA_OWNED not in data:
        store: Store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        saved = await store.async_load() or {}
        data[DATA_STORE] = store
        data[DATA_OWNED] = set(saved.get("owned", []))
    return data[DATA_STORE], data[DATA_OWNED]


async def async_setup_entry(hass: HomeAssistant, entry: TrvGuardConfigEntry) -> bool:
    """Create one guard per configured thermostat."""
    store, owned = await _async_owned(hass)

    @callback
    def save_owned() -> None:
        # Written at once (not delayed): a hold must be on disk before a crash
        # or restart, or it would be mistaken for another plugin's afterwards.
        snapshot = {"owned": sorted(owned)}
        hass.async_create_task(store.async_save(snapshot), "vtherm_trv save holds")

    opts = _options(entry)
    park = opts.get(CONF_PARK_TEMPERATURE)
    runtime = GuardRuntime(store=store, owned=owned)
    for vtherm_entity_id in opts.get(CONF_THERMOSTATS, []):
        runtime.guards[vtherm_entity_id] = TrvGuard(
            hass,
            vtherm_entity_id,
            stop_margin=float(opts.get(CONF_STOP_MARGIN, DEFAULT_STOP_MARGIN)),
            restart_gap=float(opts.get(CONF_RESTART_GAP, DEFAULT_RESTART_GAP)),
            park_temperature=float(park) if park not in (None, "") else None,
            owned=owned,
            save_owned=save_owned,
        )
    entry.runtime_data = runtime

    # Holds restored by VTherm for a thermostat no longer guarded are released:
    # nothing would ever release them otherwise.
    for stale in owned - set(runtime.guards):
        orphan = TrvGuard(hass, stale, 0, 0, None, owned, save_owned)
        orphan.enabled = False
        runtime.orphans.append(orphan)

    # The switches restore the enable state before the guards start deciding.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    for guard in [*runtime.guards.values(), *runtime.orphans]:
        guard.start()

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: TrvGuardConfigEntry) -> bool:
    """Stop the guards. Holds are kept: VTherm restores them and the next setup takes them back."""
    runtime = entry.runtime_data
    for guard in [*runtime.guards.values(), *runtime.orphans]:
        guard.stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The integration is removed: hand every held thermostat back to VTherm."""
    store, owned = await _async_owned(hass)
    for vtherm_entity_id in list(owned):
        guard = TrvGuard(hass, vtherm_entity_id, 0, 0, None, owned, lambda: None)
        await guard.async_release()
    if owned:
        _LOGGER.warning("Could not release the hold of %s; release it from VTherm", owned)
    await store.async_remove()
    data = hass.data.get(DOMAIN, {})
    data.pop(DATA_OWNED, None)
    data.pop(DATA_STORE, None)
