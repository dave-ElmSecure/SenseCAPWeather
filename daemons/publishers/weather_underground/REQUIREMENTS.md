# SenseCAP Weather Underground Publisher Requirements

The SenseCAP Weather Underground Publisher Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to Weather Underground using the [PWS Upload Protocol](https://support.weather.com/s/article/PWS-Upload-Protocol?language=en_US).
4. Prior to publishing, the data shall be converted from the units used by the SenseCAP portal to those needed by the PWS protocol.