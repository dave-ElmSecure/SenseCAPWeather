# SenseCAP MQTT Publisher Requirements

The SenseCAP MQTT Publisher Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to an MQTT broker (MQTT 3.1.1) so that [Home Assistant](https://www.home-assistant.io)'s MQTT integration picks the station up through MQTT discovery, as one device with one entity per measurement, with no configuration needed on the Home Assistant side.
4. Use only the Python standard library: the MQTT client is implemented in this daemon, not taken from a third-party package.
5. Publish values in metric units with Home Assistant device classes, so Home Assistant converts them to the user's chosen unit system.
6. Publish discovery configs and state as retained messages at QoS 1, and treat a reading as published only once the broker has acknowledged every message.
7. Never write the broker password to a log file.
