# Pi backups

Nightly backups of the Raspberry Pi that runs the SenseCAP daemons, the Apache endpoints, Home Assistant and Mosquitto, pulled to a Mac over SSH. The point is to survive the Pi's SD card failing: nothing is stored on the Pi itself.

## What's backed up

`sensecap-backup-archive.sh` runs on the Pi as root and writes one gzipped tar archive to stdout, containing:

| Path on the Pi | What it is |
|---|---|
| `/opt/homeassistant/config` | Home Assistant's whole config, including `.storage` (integrations, users, dashboards). The database is a consistent snapshot taken with SQLite's online backup API; logs are left out. |
| `/etc/mosquitto` | Broker config and password file |
| `/etc/sensecap-weather` | Every daemon's `.ini`, with its credentials |
| `/etc/systemd/system/sensecap-*.service` | The daemons' unit files |
| `/var/tmp/SenseCAP.data`, `/var/tmp/sensecap-*` | Latest reading, each daemon's status, last-published marker and rain-tracking state, and OpenWeatherMap's registered station id |
| `/opt/weatherstation/apache` | The Apache CGI deployment and its `config.ini` (not its cache) |
| `/etc/apache2`, `/etc/netplan` | Apache and network (Wi-Fi) config |
| `/root/mqtt-homeassistant-login.txt` | Home Assistant's broker login |

Daemon code isn't included; it comes from this repo. A backup is about 2 MB.

**Backups hold passwords and API keys in plain text.** They're saved readable only by you, in a folder only you can open. If Time Machine backs up your Mac, make sure its backups are encrypted.

## How it runs

`pull-pi-backup.sh` runs on the Mac every hour from a launchd job, and at login. It takes a backup only when the newest is at least 20 hours old, so you get one a day. Because it checks hourly rather than at a fixed time, a night when the Mac is asleep, shut, or away from home only delays the backup until the Mac is next on the Pi's network.

Each backup is kept only if SSH succeeded and the archive reads back as valid. After a good backup, backups older than 30 days are deleted, but the newest 7 are always kept, so a long run of failures never removes the last good ones. If the newest backup is more than 3 days old, you get a macOS notification.

| | |
|---|---|
| Backups | `~/Backups/dmercer-server-rpi-1/dmercer-server-rpi-1-YYYYMMDD-HHMMSS.tar.gz` |
| Log | `~/Library/Logs/sensecap-pi-backup.log` |
| Job | `~/Library/LaunchAgents/org.davemercer.sensecap-pi-backup.plist` |
| Installed pull script | `~/Library/Application Support/SenseCAPPiBackup/pull-pi-backup.sh` |
| On the Pi | `/usr/local/sbin/sensecap-backup-archive` |

## Installing

From a clone of this repo on the Mac, as yourself (not sudo):

```
bash scripts/pi_backup/install-mac.sh                  # or --host OTHER_PI
```

It installs the archive script on the Pi, installs the pull script and the launchd job on the Mac, and takes the first backup. It needs SSH to the Pi with your key (no password prompt) and passwordless `sudo` there. Re-run it after changing any of these files. `uninstall-mac.sh` removes everything except the backups themselves.

To take a backup right now: `bash ~/Library/Application\ Support/SenseCAPPiBackup/pull-pi-backup.sh --force`.

## Restoring

On a freshly installed Pi (same host name, Ubuntu, your SSH key):

1. Copy the newest backup over: `scp ~/Backups/dmercer-server-rpi-1/<newest>.tar.gz dmercer-server-rpi-1:/tmp/`
2. Reinstall the software: Docker and the Home Assistant container (same `docker run` as before, with `/opt/homeassistant/config` as `/config`), `sudo apt-get install mosquitto mosquitto-clients apache2`, and each SenseCAP daemon with its installer from this repo. The installers leave an existing `.ini` alone, so the order relative to step 3 doesn't matter.
3. Unpack the backup over the system, then restart everything:
   ```
   sudo tar -xzpf /tmp/<newest>.tar.gz -C /
   sudo systemctl daemon-reload
   sudo systemctl restart mosquitto apache2 'sensecap-*'
   sudo docker restart homeassistant
   ```
   To restore just one thing, list the archive with `tar -tzf` and extract only that path, e.g. `sudo tar -xzpf /tmp/<newest>.tar.gz -C / etc/sensecap-weather`.

Restoring `/etc/netplan` puts back the Wi-Fi settings; check them with `sudo netplan try` before rebooting a headless Pi.
