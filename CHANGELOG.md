# Changelog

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
