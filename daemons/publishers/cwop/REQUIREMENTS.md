# SenseCAP Weather Citizen Weather Observer Program (CWOP) Publisher Requirements

The SenseCAP CWOP Publisher Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../../REQUIREMENTS.md).
2. Monitor the data file produced by the [SenseCAP Weather Poller](../../poller).
3. When the data has changed, publish the new data to CWOP using the approved protocol.
4. Prior to publishing, the data shall be converted from the units used by the SenseCAP portal to those needed by the CWOP protocol.
5. The APRS `P` field shall reflect rain accumulated since local midnight only, and the APRS `p` field shall reflect rain accumulated in the trailing 24 hours, never SenseCAP's raw Rain Accumulation measurement (`4213`, a running total since the station was last reset) relayed as-is for either. Neither field shall ever be negative. The state needed to derive them (today's running total, the local day it belongs to, the log of recent increments backing the trailing-24-hour window, and the last raw counter value seen) shall be persisted to disk and survive a daemon restart, a host reboot, and a reinstall/upgrade (re-running `install.sh`) without resetting either total to zero mid-day — see `rain_tracker.py` and [README.md](README.md)'s "Unit conversion".