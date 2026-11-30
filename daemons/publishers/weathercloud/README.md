# SenseCAP Weathercloud Publisher

The SenseCAP Weathercloud Publisher consumes data from the file produced by the [SenseCAP Poller](../../poller/) and publishes it to [Weathercloud](https://weathercloud.net). It follows the same pattern as the [`windy`](../windy/) publisher, including its rate limit, and the [`weather_underground`](../weather_underground/) publisher's daily-rain tracking.

See [REQUIREMENTS.md](REQUIREMENTS.md) for the formal requirements, and the common [daemons requirements](../../REQUIREMENTS.md) for what it shares with every other daemon (logging, status reporting, install/uninstall).

## Layout

- `src/`:
  - `publisher.py`: entry point and check loop (data-file watching, the last-published marker, the upload interval and age limit).
  - `config.py`: loads and validates `weathercloud_publisher.ini`.
  - `unit_conversion.py`: maps each SenseCAP measurement to its Weathercloud field (see "Unit conversion").
  - `daily_rain_tracker.py`: turns SenseCAP's since-reset rain counter into rain since local midnight. It's a copy of the Weather Underground publisher's.
  - `weathercloud_client.py`: builds and sends the upload, and interprets Weathercloud's response.
  - `status_report.py`: the status report used by `weathercloud-publisher-status.sh`.
- `scripts/`: `weathercloud-publisher-start.sh`, `-stop.sh`, `-restart.sh`, `-status.sh`.
- `installer/`: `install.sh`, `uninstall.sh`, `config.ini.example`, `sensecap-weathercloud-publisher.service`.

## Configuration

`weathercloud_publisher.ini` is installed at `/etc/sensecap-weather/weathercloud_publisher.ini`. For a local run, override the path with `SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG`.

```ini
[weathercloud]
weathercloud_id = YOUR_WEATHERCLOUD_ID
weathercloud_key = YOUR_WEATHERCLOUD_KEY
host = http://api.weathercloud.net/v01/set

[publisher]
check_interval_seconds = 60
upload_interval_seconds = 600
```

Create the device at https://app.weathercloud.net, then open Devices, the device's settings (gear icon), and Link device. That page shows the Weathercloud ID and key. `upload_interval_seconds` is the shortest gap between uploads. The free Basic and Plus plans accept one every 10 minutes (600). Pro and Premium accept one a minute, and the minimum here is 60.

## Installing and running

```
sudo bash daemons/publishers/weathercloud/installer/install.sh
```

The installer works like the other publishers'. It prompts for the Weathercloud ID, the key and the check interval. Non-interactive installs take `--weathercloud-id ID --weathercloud-key KEY --check-interval N`. Undo it with `uninstall.sh` in the same directory.

To run it in the foreground without installing:

```
SENSECAP_WEATHERCLOUD_PUBLISHER_CONFIG=/path/to/weathercloud_publisher.ini \
SENSECAP_WEATHERCLOUD_PUBLISHER_LOG_DIR=/tmp/sensecap-weathercloud-publisher-log \
python3 daemons/publishers/weathercloud/src/publisher.py --once
```

`SENSECAP_WEATHERCLOUD_PUBLISHER_STATUS_DIR` (default `/var/tmp`) moves the status file, the last-published marker and the daily-rain state.

## Unit conversion

Weathercloud takes metric values multiplied by 10 and sent as whole numbers, so 21.4 °C is sent as `temp=214`.

| SenseCAP measurement | Weathercloud field | Sent as |
|---|---|---|
| Air Temperature (`4097`) | `temp` | °C × 10 |
| Air Humidity (`4098`) | `hum` | % |
| Barometric Pressure (`4101`) | `bar` | hPa × 10 |
| Wind Direction (`4104`) | `wdir`, `wdiravg` | ° |
| Wind Speed (`4105`) | `wspd`, `wspdavg` | m/s × 10 |
| Peak Wind Gust (`4191`) | `wspdhi` | m/s × 10 |
| Rainfall, hourly (`4113`) | `rainrate` | mm/h × 10 |
| UV Index (`4190`) | `uvi` | index × 10 |
| *(4097 + 4098)* | `dew` | dew point, °C × 10 |
| *(4097 + 4105)* | `chill` | NWS wind chill, °C × 10 (the air temperature above 50 °F or below 3 mph) |
| *(4097 + 4098)* | `heat` | NWS heat index, °C × 10 (the air temperature below 80 °F) |
| *(4213)* | `rain` | rain since local midnight, mm × 10 |

Light Intensity (`4099`) is left out: lux has no fixed conversion to W/m². Pressure is sent as the station reports it. Weathercloud asks for sea-level pressure, which would need the station's altitude, so this is the same compromise the Weather Underground publisher makes.

## Responses, rate and age limits

Weathercloud publishes no API documentation. The request and responses here follow the long-standing open-source uploaders, pywws's in particular.

- The request is `GET <host>?wid=…&key=…&ver=…&type=481&<fields>`. The key is masked in the log.
- Success is a response body of `200`. Errors come back as a body of `400` (bad request), `401` (wrong ID or key), `429` (too frequent) or `500`. Each is logged, and the reading is retried on the next check. A `429` also holds uploads for a full `upload_interval_seconds`.
- **Rate limit:** after an accepted upload, newer readings are held until `upload_interval_seconds` have passed. Then the newest one is sent.
- **Age limit:** Weathercloud takes no observation time and dates each upload when it arrives. A reading more than 30 minutes old (the poller has stopped) is logged once and marked as handled rather than sent with the wrong time.

**Not yet tested against a live Weathercloud device from this repo.** Run `publisher.py --once` against your own device and check the log before relying on it.
