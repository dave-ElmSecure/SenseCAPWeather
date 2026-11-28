# SenseCAP Windy Publisher Requirements

The SenseCAP Windy Publisher Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to [Windy](https://www.windy.com) using the Windy Stations API v2 observation upload (`GET /api/v2/observation/update` — see https://stations.windy.com/api-reference).
4. Prior to publishing, the data shall be converted from the units used by the SenseCAP portal to those needed by the Windy API.
5. The daemon shall never upload to Windy more than once every 5 minutes (Windy's documented limit), and when Windy answers HTTP 429 it shall send nothing further until the `retry_after` time Windy returns.
6. The station password shall be sent in an `Authorization: Bearer` header, never in the request URL, so it can't reach a log file.
