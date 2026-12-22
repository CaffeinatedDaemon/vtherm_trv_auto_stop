<p align="center">
  <img src="images/logo.png" alt="VTherm TRV Guard logo" width="200" height="200">
</p>

<h1 align="center">VTherm TRV Guard</h1>

<p align="center">
  <b>Stop TRVs in rooms that are already warm from firing your boiler.</b><br>
  A plugin for <a href="https://github.com/jmcollin78/versatile_thermostat">Versatile Thermostat</a> with heat-only radiator valves.
</p>

<p align="center">
  <a href="https://github.com/CaffeinatedDaemon/vtherm_trv_auto_stop/releases"><img src="https://img.shields.io/github/v/release/CaffeinatedDaemon/vtherm_trv_auto_stop?style=flat-square" alt="Release"></a>
  <a href="https://hacs.xyz"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5?style=flat-square" alt="HACS Custom"></a>
  <a href="https://github.com/CaffeinatedDaemon/vtherm_trv_auto_stop/actions/workflows/validate.yml"><img src="https://img.shields.io/github/actions/workflow/status/CaffeinatedDaemon/vtherm_trv_auto_stop/validate.yml?style=flat-square&label=validate" alt="Validate"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/CaffeinatedDaemon/vtherm_trv_auto_stop?style=flat-square" alt="License"></a>
</p>

---

## 🔥 The problem

Versatile Thermostat (VTherm) can turn a central boiler on when enough rooms ask
for heat. With TRVs (an `over_climate` VTherm), a room "asks for heat" whenever
its **TRV's own `hvac_action` is `heating`**. VTherm does not compare the room
temperature with the target.

TRVs often keep their valve open at or just above the target, so the boiler keeps
firing for rooms that are already warm.

The [auto start/stop plugin](https://github.com/jmcollin78/vtherm_auto_start_stop)
does not help here. It stops a device by switching it **off**, and many TRVs only
offer `heat`.

## ✅ What this plugin does

**A room at or above its target gets no vote for the boiler.**

| Room temperature                | What the guard does                                                                                                                                                       |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **≥ target + stop margin**      | **Holds** the thermostat: VTherm stops sending commands to its TRVs (nothing is switched off), and each TRV is set to its minimum setpoint. The valve closes and the TRV reports `idle`. |
| **≤ target − restart gap**      | **Releases** it: VTherm takes control back and sends your target again.                                                                                                   |
| in between                      | Keeps its current state. This gap stops the boiler cycling around the target.                                                                                             |

```mermaid
stateDiagram-v2
    direction LR
    Watching --> Holding: room ≥ target + margin
    Holding --> Watching: room ≤ target − gap
    Holding --> Watching: guard off / VTherm off / no room temp
    note right of Holding
        TRVs parked at minimum setpoint
        hvac_action = idle → no boiler vote
    end note
```

- **Levels: Instant, Fast, Medium, Slow.** Like VTherm auto start/stop, the guard
  can confirm that a room really is warm before holding it, and waits a minimum
  time between switches so the boiler is not short-cycled.
- **Uses VTherm's own room sensor and target.** It does not depend on the TRV's
  internal sensor, external-sensor quirks or self-regulation setpoints.
- **Built on VTherm's inhibition API.** Your mode, preset and target are kept.
  Presets and schedules keep working while a room is held.
- **Survives restarts.** VTherm restores the hold, and the guard knows which
  holds are its own.
- **Per-room switch.** Turn the guard off for one room at any time.
- **Dashboard tile** in the Versatile Thermostat dashboard explains what is
  going on.

## 📋 Requirements

- Home Assistant **2026.11** or later
- Versatile Thermostat **13.0** or later (it has the inhibition API plugins use)
- Thermostats of type **`over_climate`** driving TRV `climate` entities

## 📦 Installation

### HACS (recommended)

1. In HACS, open the menu ⋮ → **Custom repositories**.
2. Add `https://github.com/CaffeinatedDaemon/vtherm_trv_auto_stop` with type **Integration**.
3. Install **VTherm TRV Guard**, then restart Home Assistant.

### Manual

1. Download the latest [release](https://github.com/CaffeinatedDaemon/vtherm_trv_auto_stop/releases).
2. Copy `custom_components/vtherm_trv` into your Home Assistant
   `config/custom_components/`, so that `manifest.json` is at
   `config/custom_components/vtherm_trv/manifest.json`.
3. Restart Home Assistant.

## ⚙️ Configuration

Go to **Settings → Devices & services → Add integration → VTherm TRV Guard**.

| Option                   | Default    | Meaning                                                                                       |
| ------------------------ | ---------- | --------------------------------------------------------------------------------------------- |
| Thermostats to guard     | —          | The `over_climate` VTherms whose TRVs are guarded.                                            |
| Default stop margin      | `0.0 °C`   | Seed for new rooms: hold once the room reaches *target + margin*. A negative value holds just before the target. |
| Default restart gap      | `0.3 °C`   | Seed for new rooms: release once the room falls to *target − gap*.                            |
| TRV park setpoint        | *(empty)*  | Setpoint given to the TRVs while held. Empty uses each TRV's own minimum (usually 5 °C).      |

Change these at any time with **Configure** on the integration. Only
over_climate (TRV) thermostats are offered. The margin and gap only seed a room
the first time it is guarded. After that, each room has its own **stop margin**
and **restart gap** controls, in the dashboard tab or on the room's device.

> [!NOTE]
> Settings are per **thermostat** (room), not per TRV. VTherm holds a thermostat
> as a whole, and all TRVs of a room share its room sensor, so a room with two
> TRVs holds and releases both together.

> [!WARNING]
> Only pick room thermostats. Never pick a thermostat that drives the boiler
> receiver itself. The central boiler entity is not a TRV of a room thermostat,
> so the guard never touches it.

### Zigbee2MQTT vote filter (recommended for Zigbee2MQTT TRVs)

VTherm counts a TRV's boiler vote from the TRV entity's own `hvac_action`, not
from the thermostat's mode. Some valves keep reporting `heat` for a while after
being parked at their minimum setpoint, so a held room can still fire the boiler.

Turn on **Zigbee2MQTT vote filter** in the integration's options. For each
guarded TRV paired with Zigbee2MQTT, the plugin sets this per-device override
through the Zigbee2MQTT API. Zigbee2MQTT saves it and re-announces the device;
no restart, no file editing:

```yaml
homeassistant:
  climate:
    action_template: >-   # heating only while the valve heats AND setpoint > park + 1 °C
```

- A parked TRV always reports `idle`. Normal heating is unchanged.
- Only the TRVs of the guarded thermostats are changed, never the boiler receiver.
  Other options of each device are kept.
- Turning the option off, dropping a room or removing the integration restores
  Zigbee2MQTT's default.
- The per-TRV result is in the status sensor's `z2m_vote_filter` attribute
  (`applied`, `pending`, `not a Zigbee2MQTT device` or `error: …`).
- Needs the MQTT integration. Change **Zigbee2MQTT base topic** if yours is not
  `zigbee2mqtt`.

### Levels

Each room has a **TRV guard level** select. It sets how cautiously the guard
switches.

| Level              | Minimum time between switches | Score needed to hold | Character                                   |
| ------------------ | ----------------------------- | -------------------- | ------------------------------------------- |
| Instant (default)  | none                          | none                 | Holds as soon as the room reaches target    |
| Fast               | 5 min                         | 1 °C·min             | Holds quickly, ignores brief spikes         |
| Medium             | 10 min                        | 3 °C·min             | Balanced                                    |
| Slow               | 20 min                        | 6 °C·min             | Fewest switches, gentlest on the boiler     |

How the smarter levels decide, in plain words:

1. **Score.** Each minute the room spends above target adds *(room − target) ×
   minutes* to a score. Time below target takes it away. When the room crosses
   the target, the score is halved rather than reset, so a short wobble does not
   restart the count. For example, Medium holds after 0.3 °C above target for
   10 minutes, or 0.6 °C above for 5.
2. **Trend.** The room temperature is projected ahead with VTherm's temperature
   trend. A room that is above target but already cooling fast is not held, and
   a held room that is cooling is released a little early, so it never gets cold.
3. **Minimum time.** After a hold or a release, the next switch waits for the
   level's minimum time. This protects the boiler from short cycles.
4. **You stay in control.** Changing the target, preset or mode, or turning the
   guard back on, clears the wait so the guard decides at once. A held room that
   falls a full 1 °C below the release line is released at once, whatever the
   level.

### Entities

Each guarded thermostat's device gets the entities below. Their names start with
the thermostat's name, for example *Living Room TRV guard status*.

| Entity                                         | Description                                                                                       |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| `switch.<thermostat>_trv_guard`                | Turns the guard on or off for that room (on by default). Turning it off releases a hold at once. |
| `sensor.<thermostat>_trv_guard_status`         | What the guard is doing, as text: *Temperature reached*, *Confirming temperature*, *Heating*, … Put it on any card. |
| `select.<thermostat>_trv_guard_level`          | Instant, Fast, Medium or Slow (see [Levels](#levels)).                                            |
| `number.<thermostat>_trv_guard_stop_margin`    | This room's stop margin.                                                                          |
| `number.<thermostat>_trv_guard_restart_gap`    | This room's restart gap.                                                                          |
| `button.<thermostat>_trv_guard_release_hold`   | Recovery: hands the thermostat back to VTherm now, whoever placed the hold.                      |
| `binary_sensor.<thermostat>_trv_guard_holding` | On while the room is held.                                                                        |

Attributes of the holding sensor: `reason`, `room_temperature`,
`target_temperature`, `hold_from`, `release_below`, `level`, `trv_entities`.
The status sensor adds `score`, `score_threshold`, `min_minutes` and
`projected_temperature`.

| Status / `reason`    | Shown as                              | Meaning                                                        |
| -------------------- | ------------------------------------- | -------------------------------------------------------------- |
| `at_target`          | Temperature reached                   | Holding: room at target, TRVs parked                           |
| `release_pending`    | Temperature reached (resuming soon)   | Holding, room cooled; waiting for the level's minimum time     |
| `confirming`         | Confirming temperature                | At target, the score or minimum time is not reached yet        |
| `below_target`       | Heating                               | Watching: TRVs heating normally                                |
| `disabled` | Guard off | Guard switch is off                                            |
| `not_heating` | Thermostat off | You set the thermostat to off                                  |
| `vtherm_not_heating` | Thermostat off (window, safety or central mode) | VTherm is off for another reason (window, safety, central mode) |
| `no_temperature` | No room temperature | No room temperature; VTherm is in control                      |
| `other_inhibition` | Held by another plugin | Another plugin holds this thermostat; the guard leaves it alone |

## 📊 Versatile Thermostat dashboard

If the Versatile Thermostat dashboard is installed, the plugin adds two things to
each guarded thermostat. No change to the dashboard is needed.

**Settings tab.** A **TRV guard** section in the thermostat's menu, under
*Features*, next to the other feature settings. It shows the live status and
lets you turn the guard on or off and set the level, stop margin and restart gap.
Each change applies immediately.

**Overview tile.** A **TRV guard** tile. While a room is held, the dashboard's own status only says
*"control withdrawn by a plugin"*. The tile explains it:

- the state: **Holding**, **Watching** or **Off**
- the reason in plain words
- room and target temperatures
- *Holds from* or *Resumes below*
- the TRVs, and the guard on/off switch

> [!NOTE]
> While a room is held, the VTherm card shows **Off** with the reason
> `hvac_off_inhibition`. Home Assistant only allows a fixed set of modes, so it
> cannot say "Temperature reached" there. Show the **TRV guard status** sensor next
> to the thermostat instead. Heating resumes by itself when the room cools below
> *target − gap*.

## 🧪 Try it on one room first

1. Turn every guard switch off except one room's.
2. Lower that room's target below the current room temperature. Within a few
   seconds:
   - the room's `binary_sensor.<thermostat>_trv_guard_holding` sensor turns on
   - the TRV setpoint drops to its minimum and its `hvac_action` becomes `idle`
     (some TRVs report this at their next update)
   - the TRV disappears from `active_device_ids` of VTherm's "active devices for
     boiler" sensor
3. Raise the target above the room temperature by more than the restart gap. The
   hold is released and the TRV can call for heat again.
4. Put your normal targets back and turn the other guard switches on.

## ↩️ Uninstalling

Delete the integration in **Settings → Devices & services**. That releases every
hold it owns. Then remove it in HACS, or delete the folder.

> [!IMPORTANT]
> Delete the integration in Home Assistant **before** removing its files.
> Otherwise a held thermostat stays off: reinstall, then delete the integration.

## 🐛 Troubleshooting

Enable debug logs:

```yaml
logger:
  logs:
    custom_components.vtherm_trv: debug
```

- **Not in "Add integration"**: check `manifest.json` is directly in
  `config/custom_components/vtherm_trv/`, restart, then hard-refresh the browser
  (Ctrl+F5).
- **"Icon not available"**: restart Home Assistant fully. It only reads the
  integration's `brand/` icons at startup (needs Home Assistant 2026.3 or later).
  Then hard-refresh the browser.
- **No dashboard tile**: hard-refresh the dashboard. If it is still missing, check
  the browser console (F12) for messages mentioning `vtherm_trv`.
- **Status says "Held by another plugin"** but you use no other inhibition
  plugin: press **Release hold** (button entity or dashboard tab). The guard
  takes over again on its next check.
- **TRV stays `heating` while held**: check the TRV accepted the park setpoint
  (its `temperature` attribute). Some TRVs only report `idle` at their next
  update.

Report a problem in [Issues](https://github.com/CaffeinatedDaemon/vtherm_trv_auto_stop/issues).
Include the holding sensor's attributes and a debug log.

## 🛠️ Development

The hold/release rule lives in a pure module
(`custom_components/vtherm_trv/decision.py`) with unit tests that need no Home
Assistant:

```bash
python3 -m unittest discover -s tests -v
```

The dashboard widget is a plain ES module
(`custom_components/vtherm_trv/www/vtherm-trv-guard.js`) with no build step.

## 🙏 Credits

- [Versatile Thermostat](https://github.com/jmcollin78/versatile_thermostat) by
  jmcollin78, and its plugin API (`vtherm_api`) that makes this plugin possible.
- Inspired by [VTherm Auto Start/Stop](https://github.com/jmcollin78/vtherm_auto_start_stop).

## 📄 License

[MIT](LICENSE) © CaffeinatedDaemon
