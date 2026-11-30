# SenseCAP Weathercloud Publisher Requirements

The SenseCAP Weathercloud Publisher Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to [Weathercloud](https://weathercloud.net) using its device upload (`GET http://api.weathercloud.net/v01/set`).
4. Prior to publishing, the data shall be converted from the units used by the SenseCAP portal to those needed by Weathercloud (metric values multiplied by 10).
5. The daemon shall never upload more often than the configured upload interval (default 10 minutes, the free plans' limit; minimum 1 minute).
6. The Weathercloud key shall never be written to a log file.
