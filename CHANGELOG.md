# Changelog

## 0.4.0

- Zigbee2MQTT vote filter (opt-in): for TRVs paired with Zigbee2MQTT, sets a
  per-device Home Assistant override (`homeassistant.climate.action_template`)
  through the Zigbee2MQTT runtime API, so a TRV parked at its minimum setpoint
  reports `idle` even if its valve still says `heat`. VTherm counts boiler
  votes from that `hvac_action`, so a held room can no longer fire the boiler.
  Only the guarded thermostats' TRVs are changed, other device options are kept,
  and the override is removed when the option is turned off, a room is dropped
  or the integration is removed. Per-TRV result in the status sensor
  (`z2m_vote_filter` attribute).

## 0.3.3

- Fix: 0.3.2 failed to load ("cannot import name 'ATTR_COMPONENT'"). The
  dashboard UI is now declared through Home Assistant's `async_when_setup`.
- CI imports every module against Home Assistant, so an import error fails the
  build instead of the install.

## 0.3.2

- Fix: the dashboard tab and tile were not declared when the Versatile
  Thermostat dashboard finished loading after this integration at startup. The
  declaration now waits for the dashboard, and the log says when it is declared.

## 0.3.1

- Fix: a hold placed just before the integration reloaded (for example after
  changing its options) could be forgotten. The guard then reported the room as
  "Held by another plugin" and never released it. The record of holds is kept in
  memory across reloads and written to disk at once.
- A hold with the guard's own signature (no entry stop, TRVs parked) is adopted
  automatically, which also releases rooms stuck by the bug above.
- A hold is no longer forgotten while VTherm is still starting up, nor when a
  hold request fails but VTherm applied it.
- "Release hold" button per room (and in the dashboard tab) to hand a thermostat
  back to VTherm whoever placed the hold.

## 0.3.0

- Levels: Instant, Fast, Medium and Slow, selectable per room. The smarter levels
  confirm a room is warm with an accumulated score and its temperature trend
  before holding, and wait a minimum time between switches to protect the boiler.
- Status sensor per room: "Temperature reached", "Confirming temperature",
  "Heating", "Guard off" and more, for use on any dashboard card.
- The dashboard widget shows the level and the new states.
- Settings tab in the Versatile Thermostat dashboard: a "TRV guard" section
  under Features with status, on/off, level, stop margin and restart gap.
- Per-room stop margin and restart gap controls. The integration options now
  only seed rooms added for the first time.
- Entity names start with the thermostat's name, e.g. "Living Room TRV guard".
- Setup only offers over_climate thermostats, and accepts several at once. A
  rejected thermostat is named in the error.

## 0.2.0

- Dashboard widget: a "TRV guard" tile on each guarded thermostat in the
  Versatile Thermostat dashboard, showing the hold state, reason, thresholds and
  an on/off switch.
- The holding sensor publishes `hold_from` and `release_below`.
- Integration logo and icons.

## 0.1.0

- First release: holds an over_climate Versatile Thermostat while its room is at
  target, parks its TRVs at their minimum setpoint so they stop calling for the
  central boiler, and releases below target minus a restart gap.
