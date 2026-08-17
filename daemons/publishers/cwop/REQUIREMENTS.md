# SenseCAP Weather Citizen Weather Observer Program (CWOP) Publisher Requirements

The SenseCAP Weather Underground Publisher Daemon SHALL meed the following requirements:

1. Meet the general daemon requirements as set out [here](../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to the CWOP using the approved protocol.
4. Prior to publishing the data chall be converted from the unites used by the SenseCAP portal to those needed by the CWOP protocol.