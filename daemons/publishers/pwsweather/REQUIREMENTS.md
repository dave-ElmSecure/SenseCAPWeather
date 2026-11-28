# SenseCAP PWSWeather Publisher Requirements

The SenseCAP PWSWeather Publisher Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to [PWSWeather](https://www.pwsweather.com) using its upload API (the same query-string format as Weather Underground's [PWS Upload Protocol](https://support.weather.com/s/article/PWS-Upload-Protocol?language=en_US) — see [README.md](README.md)'s "How it differs from the Weather Underground publisher").
4. Prior to publishing, the data shall be converted from the units used by the SenseCAP portal to those needed by the PWS protocol.
5. The PWS `dailyrainin` field shall reflect rain accumulated since local midnight only, never SenseCAP's raw Rain Accumulation measurement (`4213`, a running total since the station was last reset) relayed as-is. `dailyrainin` shall never be negative. The state needed to derive it (today's running total, the local day it belongs to, and the last raw counter value seen) shall be persisted to disk and survive a daemon restart, a host reboot, and a reinstall/upgrade (re-running `install.sh`) without resetting to zero mid-day — see `daily_rain_tracker.py` and [README.md](README.md)'s "Unit conversion".