# SenseCAP AWEKAS Publisher Requirements

The SenseCAP AWEKAS Publisher Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to [AWEKAS](https://www.awekas.at) using its upload (`GET http://data.awekas.at/eingabe_pruefung.php?val=...`).
4. Prior to publishing, the data shall be converted from the units used by the SenseCAP portal to those needed by AWEKAS.
5. The daemon shall never upload more often than once every 5 minutes.
6. The password shall be sent only as its MD5 hash, and neither the password nor the hash shall be written to a log file.
