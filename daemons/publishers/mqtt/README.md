# SenseCAP MQTT Publisher

The SenseCAP MQTT Publisher reads the file the [SenseCAP Poller](../../poller/) writes and publishes each new reading to an MQTT broker, in [Home Assistant](https://www.home-assistant.io)'s MQTT discovery format. Home Assistant then shows the station as one device with an entity per measurement, with no YAML to write. Anything else that speaks MQTT (Node-RED, Telegraf, another home-automation system) can read the same state topic.

It follows the same pattern as the other publishers, such as [`windy`](../windy/): the same data-file watching, last-published marker, logging, status reporting and installer.

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements, and the common [daemons requirements](../../REQUIREMENTS.md) for what it shares with every other daemon.

## Layout

- `src/`:
  - `publisher.py`: entry point and check loop (data-file watching, the last-published marker).
  - `config.py`: loads and validates `mqtt_publisher.ini`.
  - `ha_discovery.py`: turns a reading into Home Assistant discovery configs and one state message (see "What Home Assistant gets").
  - `mqtt_client.py`: a minimal MQTT 3.1.1 publishing client, standard library only (see "MQTT client").
  - `status_report.py`: the status report used by `mqtt-publisher-status.sh`.
- `scripts/`: `mqtt-publisher-start.sh`, `-stop.sh`, `-restart.sh`, `-status.sh`.
- `installer/`: `install.sh`, `uninstall.sh`, `config.ini.example`, `sensecap-mqtt-publisher.service`.

## You need an MQTT broker

The publisher sends to a broker; it isn't one. Home Assistant's MQTT integration connects to the same broker.

- **Home Assistant OS or Supervised:** install the Mosquitto broker add-on, and create a Home Assistant user for the publisher to log in as.
- **Home Assistant Container or Core** (no add-ons): run Mosquitto yourself. On Ubuntu:
  ```
  sudo apt-get install mosquitto
  sudo mosquitto_passwd -c /etc/mosquitto/passwd sensecap        # prompts for a password
  sudo mosquitto_passwd /etc/mosquitto/passwd homeassistant       # a second login for Home Assistant
  printf 'listener 1883\nallow_anonymous false\npassword_file /etc/mosquitto/passwd\n' | sudo tee /etc/mosquitto/conf.d/sensecap.conf
  sudo chown mosquitto:root /etc/mosquitto/passwd && sudo chmod 640 /etc/mosquitto/passwd
  sudo systemctl restart mosquitto
  ```
  Then in Home Assistant, go to **Settings → Devices & services → Add integration → MQTT**, and enter the broker (`localhost` when it's on the same machine, port 1883) and the `homeassistant` login.

## Configuration

`mqtt_publisher.ini` is installed at `/etc/sensecap-weather/mqtt_publisher.ini`. For a local run, override the path with `SENSECAP_MQTT_PUBLISHER_CONFIG`.

```ini
[mqtt]
host = localhost
port = 1883
tls = false
username = YOUR_MQTT_USERNAME
password = YOUR_MQTT_PASSWORD
client_id = sensecap-mqtt-publisher

[home_assistant]
discovery_prefix = homeassistant
topic_prefix = sensecap
device_name = SenseCAP Weather Station
expire_after_seconds = 1800

[publisher]
check_interval_seconds = 60
```

- `host` / `port`: the broker. `port` defaults to 1883, or 8883 when `tls = true`.
- `tls`: connect over TLS, checking the broker's certificate against the system's trusted CAs and `host`.
- `username` / `password`: the broker login. Leave both blank only for a broker that allows anonymous clients. The password is never logged.
- `client_id`: must not be used by any other client of the same broker. A second client with the same id disconnects the first.
- `discovery_prefix`: Home Assistant's discovery prefix. Change it only if you changed it in Home Assistant's MQTT options.
- `topic_prefix`: the state is published on `<topic_prefix>/<device EUI>/state`.
- `device_name`: the device name in Home Assistant. Entity ids come from it, e.g. `sensor.sensecap_weather_station_temperature`.
- `expire_after_seconds`: how long without a new reading before Home Assistant shows the measurements as unavailable. 0 turns this off; otherwise the minimum is 600. The default of 30 minutes is about six missed 5-minute reports.
- `check_interval_seconds` (minimum 10): how often the data file is checked.

## Installing and running

```
sudo bash daemons/publishers/mqtt/installer/install.sh
```

The installer works like the other publishers'. It reuses the shared `sensecap` account and the `/opt`, `/etc` and `/var/log/sensecap-weather` directories, then prompts for the broker host, port, user name, password and check interval. Non-interactive installs take `--mqtt-host HOST --mqtt-port PORT --mqtt-username USER --mqtt-password PW --check-interval N`. TLS and the `[home_assistant]` settings aren't prompted for; edit the `.ini` afterwards and restart the service to change them. Undo it with `uninstall.sh` in the same directory.

To run it in the foreground without installing:

```
SENSECAP_MQTT_PUBLISHER_CONFIG=/path/to/mqtt_publisher.ini \
SENSECAP_MQTT_PUBLISHER_LOG_DIR=/tmp/sensecap-mqtt-publisher-log \
python3 daemons/publishers/mqtt/src/publisher.py --once
```

`SENSECAP_MQTT_PUBLISHER_STATUS_DIR` (default `/var/tmp`) moves the status file and the last-published marker. Like every publisher, it watches the fixed path `/var/tmp/SenseCAP.data`.

## What Home Assistant gets

One device, named by `device_name` and identified by the station's SenseCAP device EUI, with these entities. Each is created only if the reading has that measurement:

| Entity | From SenseCAP | Sent as | Home Assistant device class |
|---|---|---|---|
| Temperature | `4097` | °C | temperature |
| Humidity | `4098` | % | humidity |
| Pressure | `4101` | hPa (Pa / 100) | atmospheric_pressure |
| Wind speed | `4105` | m/s | wind_speed |
| Wind gust | `4191` | m/s | wind_speed |
| Wind direction | `4104` | ° | wind_direction |
| Rain rate | `4113` | mm/h | precipitation_intensity |
| Rain total | `4213` | mm, since the station was last reset | precipitation (total_increasing) |
| UV index | `4190` | UV index | none |
| Illuminance | `4099` | lx | illuminance |
| Dew point | `4202`, or computed from temperature and humidity | °C | temperature |
| CO2, Soil temperature, Soil moisture, Water temperature | `4100`, `4102`, `4103`, `4124` | ppm, °C, %, °C | carbon_dioxide, temperature, moisture, temperature |

Plus four diagnostic entities: **Battery** (%), **Battery low**, **Online** (from the poller's `station_status`), and **Last reading** (the reading's own time).

Home Assistant converts the values to your unit system (Settings → System → General), so with US customary units you see °F, inHg and mph without any change here.

**Rain.** *Rain total* is SenseCAP's running total since the station was last reset. It's marked `total_increasing`, which tells Home Assistant's statistics that a drop is a reset, not negative rain. For rain per day, week or month, add a **Utility Meter** helper (Settings → Devices & services → Helpers) on *Rain total* with a daily, weekly or monthly cycle. The statistics graph card can also show rain per day directly.

**When the station stops reporting.** Each measurement entity has `expire_after` set, so it shows as unavailable once no reading has arrived for `expire_after_seconds`. *Last reading* doesn't expire, so it keeps showing when the station was last heard from.

### MQTT topics

| Topic | Payload |
|---|---|
| `homeassistant/sensor/sensecap_<eui>/<key>/config` | One discovery config per entity (`binary_sensor` for *Battery low* and *Online*) |
| `sensecap/<eui>/state` | All current values as one JSON object, e.g. `{"temperature": 8.5, "humidity": 89, "pressure": 1001.5, …, "last_reading": "2026-12-08T23:15:53+00:00"}` |

`<eui>` is the device EUI in lower case. Every message is retained, so Home Assistant gets the latest config and values straight after a restart. The discovery configs are re-sent with every reading; they're identical each time, so Home Assistant ignores the repeats, but a broker that lost its retained messages is repopulated within one reading.

**Removing the device.** Uninstalling the publisher leaves the retained messages on the broker, so the device stays in Home Assistant. Delete it from its device page in Home Assistant, or clear the retained topics with `mosquitto_pub -r -n -t <topic>`.

## MQTT client

This repo takes no third-party packages, so `mqtt_client.py` implements the part of MQTT 3.1.1 a publisher needs, as the CWOP publisher does for APRS-IS. Each new reading opens one connection (TCP, or TLS if configured), sends CONNECT with the login, waits for CONNACK, sends each message as a retained QoS 1 PUBLISH and waits for its PUBACK, then sends DISCONNECT.

A reading counts as published only once the broker has acknowledged every message. A refused login (with the broker's reason, such as "bad user name or password"), a timeout, or a connection error is logged as a FAILURE, and the whole batch is retried on the next check. Resending is harmless because every message is retained and the same each time.

There's no long-lived connection, so no keep-alives, reconnect logic or "last will" message. Home Assistant learns that the station has gone quiet from `expire_after` instead. A request in the status report is one connection with all its messages.

**Not yet tested against Home Assistant from this repo.** The device classes, units and state classes were checked against Home Assistant 2026.12.1, and the client is tested against a local stand-in broker. Run `publisher.py --once` against your own broker and check that the device appears in Home Assistant before relying on it.
