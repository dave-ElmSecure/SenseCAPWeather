# SenseCAP ntfy Notifier

The SenseCAP ntfy Notifier watches the data file produced by the [SenseCAP Poller](../poller/) and sends a push notification through [ntfy](https://ntfy.sh) when something is wrong with the station. It sends one when no new reading has arrived for a while, when SenseCAP reports the station offline, and when SenseCAP reports its battery low. It can also send one when each of those clears. It can also forward [National Weather Service alerts](#national-weather-service-alerts) for the station's location (US only). ntfy is a free push service: subscribe to your topic in the ntfy app (Android, iOS, web) and the notifications arrive on your phone. It works with the public `ntfy.sh` server or a self-hosted one.

Like the publishers, it reads `/var/tmp/SenseCAP.data` and never talks to SenseCAP itself, so it needs no SenseCAP credentials. That is also why the NWS alerts take the station's position from `notifier.ini` rather than from SenseCAP. The battery and online state it checks come from the `station_status` field the poller writes alongside each reading (see the poller README's [Output data file](../poller/README.md#output-data-file)).

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements, and the common [daemons requirements](../REQUIREMENTS.md) for what it shares with every other daemon (logging, status reporting, install/uninstall).

## Layout

- `src/`:
  - `notifier.py`: entry point and check loop (reads the data file, persists the alert state, sends notifications).
  - `alerts.py`: the alert rules, as pure functions: which conditions are active, and which notifications that calls for.
  - `nws_watch.py`: National Weather Service alerts: fetches the alerts in force at the station's position, and decides which are new, which are updates of ones already sent, and which have ended.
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

[nws]
enabled = no
latitude =
longitude =
check_minutes = 5
ended = yes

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
| `[nws] enabled` | Send National Weather Service alerts for the station's position. Off when the section is missing. |
| `[nws] latitude`, `longitude` | The station's position in decimal degrees, west negative. Required when `enabled`. |
| `[nws] check_minutes` | Minutes between NWS checks (minimum 2). |
| `[nws] ended` | Also notify when an NWS alert ends or is cancelled. |
| `check_interval_seconds` | How often the data file is re-read (minimum 10). |

## Alerts

| Condition | Fires when | Notification |
|---|---|---|
| Not reporting | The newest reading is older than `stale_minutes`. With no data file at all, the time is counted from when the notifier started. | "Weather station not reporting: No new reading since 14:05 (52 min ago)." |
| Offline | `station_status.online` is false. | "Weather station offline" |
| Battery low | `station_status.battery_low` is true. | "Weather station battery low: … (12%)." |

The poller rewrites the data file only when a new reading arrives, so "offline" and "battery low" describe the station as of its last reading. A station that stops reporting altogether shows up as "not reporting". A data file written by a poller older than the `station_status` field only produces the "not reporting" alert.

Each condition is announced once when it starts, again every `remind_hours` while it lasts ("Still happening (12 h). …"), and once when it clears ("Weather station reporting again", "… back online", "… battery OK") if `recovery` is on. What has been sent is kept in `/var/tmp/sensecap-notifier.alerts.json`, so a restart doesn't re-send an alert. A failed send (ntfy unreachable, a bad token) is logged as a WARNING and tried again on the next check. A problem that clears before its alert was ever delivered is dropped without a recovery notice.

## National Weather Service alerts

With `[nws] enabled = yes`, every `check_minutes` the notifier asks the National Weather Service for the alerts in force at the station's position (`https://api.weather.gov/alerts/active?point=<lat>,<lon>&status=actual`, free, no key). It applies the same rules as the dashboards' alert banners (see [apache/README.md](../../apache/README.md#nws-alerts-current_weatherpy--current_weather_txtpy)): cancellations and alerts already past their end are ignored, and an alert repeated with the same event and headline counts once.

| What happens | Notification |
|---|---|
| A new alert | Title "NWS: Flood Warning"; the headline, "Until …" (host local time), the area, and what to do (or, without instructions, the description), cut to 1,500 characters. Priority by severity: Extreme `max` (🚨), Severe `high`, Moderate `default`, Minor or unknown `low`. |
| NWS updates an alert already sent (extends it, rewords it) | Nothing. The update names the alert it replaces, and quietly takes its place. |
| An alert sent earlier is no longer in force | "NWS: Flood Warning ended", priority `low`, if `ended` is on. |

These priorities replace the `[ntfy] priority` setting for NWS notifications only. The ids already announced are kept in `/var/tmp/sensecap-notifier.nws.json`. If NWS can't be reached, nothing is sent (in particular, nothing is announced as ended) and the next check tries again. A failed send is retried the same way. A point outside NWS coverage (outside the US) has no alerts. The first check after enabling it announces every alert already in force.

The topic is masked in the log: every ntfy request is logged as `POST https://ntfy.sh/******** -> HTTP 200`.

## Installing and running

```
sudo bash daemons/notifier/installer/install.sh
```

The installer works like the publishers'. It reuses the shared `sensecap` account and the `/opt`, `/etc` and `/var/log/sensecap-weather` directories, and prompts for the topic, server, access token, stale threshold, and (optionally) the station's latitude and longitude for NWS alerts. Then it installs and starts `sensecap-notifier`. Non-interactive installs take `--topic NAME --server URL --token TOKEN --stale-minutes N --nws-latitude LAT --nws-longitude LON`. To turn NWS alerts on for an existing install, add the `[nws]` section to `/etc/sensecap-weather/notifier.ini` by hand and run `systemctl restart sensecap-notifier`. Undo it with `sudo bash daemons/notifier/installer/uninstall.sh`.

To check the topic and token without waiting for a real problem, send a test notification:

```
SENSECAP_NOTIFIER_CONFIG=/path/to/notifier.ini \
SENSECAP_NOTIFIER_LOG_DIR=/tmp/sensecap-notifier-log \
python3 daemons/notifier/src/notifier.py --test
```

To run it in the foreground without installing, use the same environment and `--once` (one check, then exit) or no flag (loop). `SENSECAP_NOTIFIER_STATUS_DIR` (default `/var/tmp`) moves the status and both state files.
