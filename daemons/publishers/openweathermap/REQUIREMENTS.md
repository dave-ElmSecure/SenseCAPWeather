# SenseCAP OpenWeatherMap Publisher Requirements

The SenseCAP OpenWeatherMap Publisher Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to [OpenWeatherMap](https://openweathermap.org/stations) using the Weather Stations API 3.0 (`POST /data/3.0/measurements`).
4. Prior to publishing, the data shall be converted from the units used by the SenseCAP portal to those needed by the Weather Stations API.
5. If no OpenWeatherMap station ID is configured, the daemon shall register the station (`POST /data/3.0/stations`) once and reuse the returned ID from then on.
6. The daemon shall never upload more often than the configured upload interval (default 5 minutes, minimum 1 minute).
7. The API key shall never be written to a log file.
