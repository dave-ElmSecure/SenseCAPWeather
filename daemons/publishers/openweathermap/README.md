# SenseCAP OpenWeatherMap Publisher

The SenseCAP OpenWeatherMap Publisher consumes data from the file produced by the [SenseCAP Poller](../../poller/) and publishes it to [OpenWeatherMap](https://openweathermap.org/stations) through the Weather Stations API 3.0. It follows the same pattern as the [`windy`](../windy/) publisher.

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements, and the common [daemons requirements](../../REQUIREMENTS.md) for what it shares with every other daemon.

## Layout

- `src/`:
  - `publisher.py`: entry point and check loop (data-file watching, the last-published marker, station registration, the upload interval and age limit).
  - `config.py`: loads and validates `owm_publisher.ini`.
  - `unit_conversion.py`: maps each SenseCAP measurement to its OpenWeatherMap field (see "Unit conversion").
  - `owm_client.py`: the registration and measurement requests.
  - `status_report.py`: the status report used by `owm-publisher-status.sh`.
- `scripts/`: `owm-publisher-start.sh`, `-stop.sh`, `-restart.sh`, `-status.sh`.
- `installer/`: `install.sh`, `uninstall.sh`, `config.ini.example`, `sensecap-owm-publisher.service`.

## Configuration

`owm_publisher.ini` is installed at `/etc/sensecap-weather/owm_publisher.ini`. For a local run, override the path with `SENSECAP_OWM_PUBLISHER_CONFIG`.

```ini
[openweathermap]
api_key = YOUR_API_KEY
station_id =
external_id = sensecap-weather
station_name = SenseCAP Weather Station
latitude =
longitude =
altitude = 0
host = https://api.openweathermap.org/data/3.0

[publisher]
check_interval_seconds = 60
upload_interval_seconds = 300
```

`api_key` comes from https://home.openweathermap.org/api_keys. Measurements are sent against an OpenWeatherMap station ID:

- If the station is already registered, put its ID in `station_id`.
- If it isn't, leave `station_id` blank and fill in `latitude` and `longitude`, plus `altitude` in metres and optionally `external_id` and `station_name`. On its first upload the daemon registers the station (`POST /stations`) and saves the ID in `/var/tmp/sensecap-owm-publisher.station.json`. Every later upload, including after a restart, reuses that ID. Deleting the file makes it register a new station.

`upload_interval_seconds` is the shortest gap between uploads (minimum 60). OpenWeatherMap documents no limit, and the default of 300 matches the station's own report interval.

## Installing and running

```
sudo bash daemons/publishers/openweathermap/installer/install.sh
```

The installer works like the other publishers'. It prompts for the API key, a station ID (blank to register one), latitude, longitude and altitude, and the check interval. Non-interactive installs take `--api-key KEY --station-id ID --latitude LAT --longitude LON --altitude M --check-interval N`. The uninstaller also deletes the saved station ID file. The station itself stays registered on OpenWeatherMap.

To run it in the foreground without installing:

```
SENSECAP_OWM_PUBLISHER_CONFIG=/path/to/owm_publisher.ini \
SENSECAP_OWM_PUBLISHER_LOG_DIR=/tmp/sensecap-owm-publisher-log \
python3 daemons/publishers/openweathermap/src/publisher.py --once
```

`SENSECAP_OWM_PUBLISHER_STATUS_DIR` (default `/var/tmp`) moves the status file, the last-published marker and the saved station ID.

## Unit conversion

| SenseCAP measurement | OpenWeatherMap field | Unit |
|---|---|---|
| Air Temperature (`4097`) | `temperature` | °C |
| Air Humidity (`4098`) | `humidity` | % |
| Barometric Pressure (`4101`) | `pressure` | hPa |
| Wind Direction (`4104`) | `wind_deg` | ° |
| Wind Speed (`4105`) | `wind_speed` | m/s |
| Peak Wind Gust (`4191`) | `wind_gust` | m/s |
| Rainfall, hourly (`4113`) | `rain_1h` | mm |
| *(4097 + 4098)* | `dew_point` | °C (Magnus-Tetens) |
| *(4097 + 4098)* | `heat_index` | °C (NWS heat index, sent only at or above 80 °F) |

Each measurement also carries `station_id` and `dt` (the reading's own time, POSIX seconds). Left out:

- UV Index (`4190`) and Light Intensity (`4099`): the API has no field for them.
- Rain Accumulation (`4213`): it's SenseCAP's since-reset counter, and OpenWeatherMap's `rain_24h` is a trailing 24-hour total that can't be derived from one reading.

## Responses

The API key goes in the `appid` query parameter and is masked in every logged URL. A measurement upload answers HTTP 204. Any other status (400 input error, 401 invalid key, 404 unknown station, 429, 5xx) is logged with OpenWeatherMap's `message`, and the reading is retried on the next check. A failed registration is retried the same way. A reading more than 2 hours old (the poller has stopped) is logged once and marked as handled rather than sent.

**Not yet tested against a live OpenWeatherMap station from this repo.** The requests follow https://openweathermap.org/stations. Run `publisher.py --once` against your own key and check the log before relying on it.
