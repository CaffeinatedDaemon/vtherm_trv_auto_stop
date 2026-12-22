# Changelog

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
