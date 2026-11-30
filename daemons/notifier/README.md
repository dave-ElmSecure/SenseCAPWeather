# SenseCAP ntfy Notifier

The SenseCAP ntfy Notifier watches the data file produced by the [SenseCAP Poller](../poller/) and sends a push notification through [ntfy](https://ntfy.sh) when something is wrong with the station. It sends one when no new reading has arrived for a while, when SenseCAP reports the station offline, and when SenseCAP reports its battery low. It can also send one when each of those clears. ntfy is a free push service: subscribe to your topic in the ntfy app (Android, iOS, web) and the notifications arrive on your phone. It works with the public `ntfy.sh` server or a self-hosted one.

Like the publishers, it reads `/var/tmp/SenseCAP.data` and never talks to SenseCAP itself, so it needs no SenseCAP credentials. The battery and online state it checks come from the `station_status` field the poller writes alongside each reading (see the poller README's [Output data file](../poller/README.md#output-data-file)).

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements, and the common [daemons requirements](../REQUIREMENTS.md) for what it shares with every other daemon (logging, status reporting, install/uninstall).

## Layout

- `src/`:
  - `notifier.py`: entry point and check loop (reads the data file, persists the alert state, sends notifications).
  - `alerts.py`: the alert rules, as pure functions: which conditions are active, and which notifications that calls for.
  - `ntfy_client.py`: builds and sends one ntfy publish request.
  - `config.py`: loads and validates `notifier.ini`.
  - `status_report.py`: prints the status report used by `notifier-status.sh`.
- `scripts/`: `notifier-start.sh`, `notifier-stop.sh`, `notifier-restart.sh`, `notifier-status.sh` (thin `systemctl` wrappers plus the status report, the same as every other daemon's).
- `installer/`: `install.sh`, `uninstall.sh`, `config.ini.example` (template `notifier.ini`), and `sensecap-notifier.service`.

## Configuration

`notifier.ini` is installed at `/etc/sensecap-weather/notifier.ini`. For a local run, override the path with `SENSECAP_NOTIFIER_CONFIG`.

```ini
[ntfy]
server = https://ntfy.sh
topic = YOUR_TOPIC
token =
priority = high

[alerts]
stale_minutes = 30
battery_low = yes
offline = yes
recovery = yes
remind_hours = 12

[notifier]
check_interval_seconds = 60
```

| Setting | Meaning |
|---|---|
| `server` | ntfy server base URL. |
| `topic` | Topic to publish to. Subscribe to the same one in the app. On `ntfy.sh` anyone who knows an open topic's name can read it, so choose a long, hard-to-guess name, or protect it and set `token`. |
| `token` | ntfy access token for a protected topic, sent as `Authorization: Bearer`. Blank for an open topic. |
| `priority` | ntfy priority for every notification: `min`, `low`, `default`, `high`, `max` or `urgent`. |
| `stale_minutes` | Minutes without a new reading before the "not reporting" alert (minimum 15). |
| `battery_low`, `offline` | Turn the battery and offline alerts on or off. |
| `recovery` | Also notify when a problem clears. |
| `remind_hours` | Repeat an alert this often while the problem lasts. `0` sends it once only. |
| `check_interval_seconds` | How often the data file is re-read (minimum 10). |

## Alerts

| Condition | Fires when | Notification |
|---|---|---|
| Not reporting | The newest reading is older than `stale_minutes`. With no data file at all, the time is counted from when the notifier started. | "Weather station not reporting: No new reading since 14:05 (52 min ago)." |
| Offline | `station_status.online` is false. | "Weather station offline" |
| Battery low | `station_status.battery_low` is true. | "Weather station battery low: … (12%)." |

The poller rewrites the data file only when a new reading arrives, so "offline" and "battery low" describe the station as of its last reading. A station that stops reporting altogether shows up as "not reporting". A data file written by a poller older than the `station_status` field only produces the "not reporting" alert.

Each condition is announced once when it starts, again every `remind_hours` while it lasts ("Still happening (12 h). …"), and once when it clears ("Weather station reporting again", "… back online", "… battery OK") if `recovery` is on. What has been sent is kept in `/var/tmp/sensecap-notifier.alerts.json`, so a restart doesn't re-send an alert. A failed send (ntfy unreachable, a bad token) is logged as a WARNING and tried again on the next check. A problem that clears before its alert was ever delivered is dropped without a recovery notice.

The topic is masked in the log: every ntfy request is logged as `POST https://ntfy.sh/******** -> HTTP 200`.

## Installing and running

```
sudo bash daemons/notifier/installer/install.sh
```

The installer works like the publishers'. It reuses the shared `sensecap` account and the `/opt`, `/etc` and `/var/log/sensecap-weather` directories, and prompts for the topic, server, access token and stale threshold. Then it installs and starts `sensecap-notifier`. Non-interactive installs take `--topic NAME --server URL --token TOKEN --stale-minutes N`. Undo it with `sudo bash daemons/notifier/installer/uninstall.sh`.

To check the topic and token without waiting for a real problem, send a test notification:

```
SENSECAP_NOTIFIER_CONFIG=/path/to/notifier.ini \
SENSECAP_NOTIFIER_LOG_DIR=/tmp/sensecap-notifier-log \
python3 daemons/notifier/src/notifier.py --test
```

To run it in the foreground without installing, use the same environment and `--once` (one check, then exit) or no flag (loop). `SENSECAP_NOTIFIER_STATUS_DIR` (default `/var/tmp`) moves the status and alert-state files.
