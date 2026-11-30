# SenseCAP AWEKAS Publisher

The SenseCAP AWEKAS Publisher consumes data from the file produced by the [SenseCAP Poller](../../poller/) and publishes it to [AWEKAS](https://www.awekas.at), the Automatic WEather map (KArten) System. It follows the same pattern as the [`windy`](../windy/) publisher, including its rate limit, and the [`weather_underground`](../weather_underground/) publisher's daily-rain tracking.

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements, and the common [daemons requirements](../../REQUIREMENTS.md) for what it shares with every other daemon.

## Layout

- `src/`:
  - `publisher.py`: entry point and check loop (data-file watching, the last-published marker, the upload interval and age limit).
  - `config.py`: loads and validates `awekas_publisher.ini`.
  - `unit_conversion.py`: maps each SenseCAP measurement to its AWEKAS value (see "Unit conversion").
  - `daily_rain_tracker.py`: turns SenseCAP's since-reset rain counter into rain since local midnight. It's a copy of the Weather Underground publisher's.
  - `awekas_client.py`: builds the `val` string, sends it, and interprets AWEKAS's answer.
  - `status_report.py`: the status report used by `awekas-publisher-status.sh`.
- `scripts/`: `awekas-publisher-start.sh`, `-stop.sh`, `-restart.sh`, `-status.sh`.
- `installer/`: `install.sh`, `uninstall.sh`, `config.ini.example`, `sensecap-awekas-publisher.service`.

## Configuration

`awekas_publisher.ini` is installed at `/etc/sensecap-weather/awekas_publisher.ini`. For a local run, override the path with `SENSECAP_AWEKAS_PUBLISHER_CONFIG`.

```ini
[awekas]
username = YOUR_USERNAME
password = YOUR_PASSWORD
latitude = YOUR_LATITUDE
longitude = YOUR_LONGITUDE
language = en
host = http://data.awekas.at/eingabe_pruefung.php

[publisher]
check_interval_seconds = 60
upload_interval_seconds = 300
```

`username` and `password` are your AWEKAS data-account login, not the shop or forum account. AWEKAS's FAQ warns that special characters (ä, ö, ü, `!`, `@`) in the password can cause "password wrong" errors. `latitude` and `longitude` are in decimal degrees and are sent with every upload. `upload_interval_seconds` is the shortest gap between uploads. AWEKAS asks for no more than one every 5 minutes, so the minimum is 300.

## Installing and running

```
sudo bash daemons/publishers/awekas/installer/install.sh
```

The installer works like the other publishers'. It prompts for the username, password, latitude, longitude and check interval. Non-interactive installs take `--username U --password P --latitude LAT --longitude LON --check-interval N`. Undo it with `uninstall.sh` in the same directory.

To run it in the foreground without installing:

```
SENSECAP_AWEKAS_PUBLISHER_CONFIG=/path/to/awekas_publisher.ini \
SENSECAP_AWEKAS_PUBLISHER_LOG_DIR=/tmp/sensecap-awekas-publisher-log \
python3 daemons/publishers/awekas/src/publisher.py --once
```

`SENSECAP_AWEKAS_PUBLISHER_STATUS_DIR` (default `/var/tmp`) moves the status file, the last-published marker and the daily-rain state.

## Upload format

AWEKAS takes one reading as a single `val` query parameter: 25 fields separated by semicolons, with an empty field for anything not reported. The layout follows weewx's AWEKAS uploader, which most station software copies.

| # | Field | Source |
|---|---|---|
| 1 | username | config |
| 2 | MD5 hex of the password | config |
| 3, 4 | date `dd.mm.yyyy`, time `HH:MM` (UTC) | the reading's own time |
| 5 | temperature, °C | `4097` |
| 6 | humidity, % | `4098` |
| 7 | pressure, hPa | `4101` (Pa / 100) |
| 8 | rain since local midnight, mm | `4213`, via the daily-rain tracker |
| 9 | wind speed, km/h | `4105` (m/s × 3.6) |
| 10 | wind direction, ° | `4104` |
| 11–13 | weather condition, warning text, snow height | blank |
| 14 | language | config |
| 15 | pressure tendency | blank |
| 16 | gust, km/h | `4191` (m/s × 3.6) |
| 17 | solar radiation, W/m² | blank |
| 18 | UV index | `4190` |
| 19 | brightness, lux | `4099` |
| 20 | sunshine hours | blank |
| 21 | soil temperature, °C | `4102` (if the station has one) |
| 22 | rain rate, mm/h | `4113` |
| 23 | software name | fixed |
| 24, 25 | longitude, latitude | config |

AWEKAS has a brightness-in-lux field, so this is the one publisher that sends Light Intensity (`4099`) without a lux-to-W/m² guess.

## Responses, rate and age limits

- The password travels only as its MD5 hash. That hash is the credential, so it's masked in the log: each upload is logged with field 2 shown as `********`.
- AWEKAS answers HTTP 200 with a first line of `OK` on success, or `Benutzer/Passwort Fehler` ("user/password error") for bad credentials. That, any other answer, or an HTTP error status is logged, and the reading is retried on the next check.
- **Rate limit:** after an accepted upload, newer readings are held until `upload_interval_seconds` have passed. Then the newest one is sent.
- **Age limit:** a reading more than 2 hours old (the poller has stopped) is logged once and marked as handled rather than sent as current conditions.

**Not yet tested against a live AWEKAS station from this repo.** AWEKAS doesn't publish its upload format, so this follows weewx's implementation. Run `publisher.py --once` against your own account and check the log before relying on it.
