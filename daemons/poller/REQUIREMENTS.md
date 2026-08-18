# SenseCAP Weather Poller Daemon Requirements

The SenseCAP Weather Poller Daemon SHALL meet the following requirements:

1. Meet the general daemon requirements as set out [here](../REQUIREMENTS.md).
2. Poll weather data from the SenseCAP Portal using the `view_latest_telemetry_data` API as documented [here](https://sensecap-docs.seeed.cc/device_data.html#get-the-latest-data-of-the-device). A sample of how to communicate with the portal can be found in [this code](../../apache/cgi-bin).
3. All data shall be polled in a single request by omitting `measurement_id` from the request.
4. Upon receipt of the data from the portal, it shall be written to a file accessible for reading by other daemons running on the host.
5. The name and location of the file shall be `/var/tmp/SenseCAP.data`.
6. The format of the data in the file is at the discretion of the implementation.
7. The installer shall prompt the user for the:
   1. Device EUI
   2. API ID
   3. API Key
   4. Polling interval
8. The minimum value for the polling interval is 6 minutes.
9. The data retrieved from the SenseCAP portal contains a timestamp. The poller will use this to schedule its next poll. The next poll will be `timestamp + polling interval`.
10. The timestamp of the data pulled from the SenseCAP portal shall be written to the file.
11. If the timestamp of the new data has not changed from the last poll, the data shall not be written to the file, and the next poll shall be scheduled as `now + polling interval`.
12. If a poll results in an error, the next poll will be scheduled as `now + polling interval`.