# MQTT and Home Assistant

Optional. Audio works without it. Set it up under **Settings → MQTT / Home Assistant**; entities appear by MQTT discovery.
Tested with Home Assistant 2026.11.1 and Mosquitto 2.0.20 in Docker with a **simulated** phone (`scripts/run_homeassistant.sh`); not
yet with a real installation.

## What is published
Read-only by default: playback state, connected phone, title, pairing window, telemetry. Each control is a separate opt-in, all **off**
by default:

| Setting | Adds |
|---|---|
| Allow opening the pairing window | switch "Pairing window" (the window still closes by itself; off closes it at once) |
| Allow switching bridge playback | switch "Bridge playback" |
| Allow the test tone | button "Test tone" |
| Show paired phones, with switches | per paired phone (connected or not): switch "<name> enabled", "<name> connected" |
| Send the pairing number (sensitive) | "Pairing code", "Pairing confirmation waiting" |

## Paired phones
* The switch does what the pairing page does: off disconnects that phone only, stops only the bridge's own stream and keeps the
  pairing; on connects nothing by itself.
* Entity ids are derived from a per-device secret, not from the Bluetooth address. The **names** of all paired phones are published.
* A forgotten phone's entities disappear after about 10 s. If Bluetooth is unavailable the entities show "unavailable" and are kept.
  Switching the opt-in or MQTT off removes them; so does a factory reset made while the bridge is connected to the broker. If the broker
  is unreachable at that moment, delete the retained topics `…/dev_*` by hand.

## Commands
Commands are not stored. A command with the MQTT **retain** flag (replayed by the broker on every reconnect) is ignored, so a stale
`ON` cannot reopen pairing or re-enable a phone. Do not publish commands retained.

## The pairing number
Only with **Settings → Bluetooth → Confirm pairing** (numeric comparison). The number is published only while a request waits, never
retained, never logged or stored by the bridge, cleared afterwards, and Home Assistant drops it by itself after 30 s
(`expire_after`). **Allowing or denying stays on the bridge's web page**; MQTT cannot answer a pairing request. Treat the page, not Home
Assistant, as the place to compare: anyone who can write to the topic can display a false number.

Home Assistant **does** keep what it receives. Not retaining it on MQTT does not prevent that:
* **Recorder / history:** exclude the entity *before* you switch the option on. In `configuration.yaml`:
  ```yaml
  recorder:
    exclude:
      entity_globs:
        - sensor.*_pairing_code
  ```
  Restart Home Assistant. (Tested in the lab: the number then never appears in history, while other entities are recorded.) If you
  already have a `recorder:` section, add the line there. Renaming the entity breaks the pattern.
* **Other places:** every Home Assistant user can read the current state; automations, traces, notifications, the logbook of a
  renamed copy, MQTT debugging ("Listen to a topic") and backups of a database recorded before the exclusion can hold it.
* **Transport:** enable TLS to the broker, otherwise the number crosses the network in clear text.

## Broker access control
Give the bridge its own user. Anyone who may publish to `btbridge/<id>/cmd/#` controls the enabled functions; anyone who may subscribe
reads names and, if enabled, the number. Mosquitto ACL example (`<id>` is in the topics the bridge publishes):
```
user hifibridge
topic write btbridge/<id>/#
topic read btbridge/<id>/cmd/#
topic readwrite homeassistant/+/<id>/#

user homeassistant
topic readwrite btbridge/<id>/#
topic readwrite homeassistant/#
```
The bridge reads its own discovery topics to clean up entities of phones that no longer exist. The ACL above is an example; it has not
been run in the lab.
