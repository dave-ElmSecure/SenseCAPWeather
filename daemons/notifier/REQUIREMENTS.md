# SenseCAP ntfy Notifier Requirements

The SenseCAP ntfy Notifier Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../poller), and never write to it.
3. Send a push notification through [ntfy](https://ntfy.sh) (the public server or a self-hosted one) when:
   1. no new reading has arrived for a configurable number of minutes (minimum 15, default 30);
   2. SenseCAP reports the station offline (can be turned off);
   3. SenseCAP reports the station's battery low (can be turned off).
4. Send each alert once per incident, with an optional repeat reminder at a configurable interval while it lasts, and an optional notice when it clears.
5. Persist which alerts have been sent, so a restart doesn't repeat them, and retry an alert whose send failed on the next check.
6. Never write the ntfy topic or access token to a log file.
