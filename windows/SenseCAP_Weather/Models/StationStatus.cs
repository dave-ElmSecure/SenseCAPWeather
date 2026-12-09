using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Models;

/// <summary>The station's own health as SenseCAP reports it (<c>view_device_running_status</c>), for the dashboard's warning banner. Port of StationStatus.swift.</summary>
/// <param name="IsOnline">Whether SenseCAP considers the station online (<c>online_status</c> 1).</param>
/// <param name="IsBatteryLow">Whether SenseCAP flags the battery as low (<c>battery_status</c> 0).</param>
/// <param name="BatteryPercent">Battery level 0–100 (<c>battery_digit</c>), or null if not reported.</param>
/// <param name="ReportIntervalMinutes">How often the station reports, in minutes (<c>report_frequency</c>), or null when SenseCAP doesn't know (-1 or 0).</param>
public sealed record StationStatus(bool IsOnline, bool IsBatteryLow, int? BatteryPercent, int? ReportIntervalMinutes);

/// <summary>Which kind of problem a <see cref="StationWarning"/> is.</summary>
public enum StationWarningKind
{
    /// <summary>No new reading since <see cref="StationWarning.Since"/>.</summary>
    Stale,
    /// <summary>SenseCAP reports the station offline (only when the readings aren't stale yet).</summary>
    Offline,
    /// <summary>SenseCAP reports the battery low; <see cref="StationWarning.BatteryPercent"/> carries the level when known.</summary>
    BatteryLow,
}

/// <summary>One problem to warn about at the top of the dashboard.</summary>
/// <param name="Kind">Which problem.</param>
/// <param name="Since">For Stale: the newest reading's time; otherwise null.</param>
/// <param name="BatteryPercent">For BatteryLow: the level, if known; otherwise null.</param>
public sealed record StationWarning(StationWarningKind Kind, DateTimeOffset? Since = null, int? BatteryPercent = null);

/// <summary>Decides which <see cref="StationWarning"/>s apply. A line-for-line port of StationStatus.swift's <c>StationHealth</c>.</summary>
public static class StationHealth
{
    /// <summary>How old the newest reading may get before the dashboard warns: 30 minutes, or three report intervals for a station reporting less often than every 10 minutes.</summary>
    /// <param name="status">The station's status, or null if unknown.</param>
    /// <returns>The threshold.</returns>
    public static TimeSpan StaleThreshold(StationStatus? status) =>
        TimeSpan.FromMinutes(Math.Max(30, 3 * (status?.ReportIntervalMinutes ?? 0)));

    /// <summary>The warnings to show right now.</summary>
    /// <param name="latestReading">Time of the newest reading, or null if none yet (no staleness warning then).</param>
    /// <param name="status">The station's status, or null if that fetch hasn't succeeded (no offline/battery warnings then).</param>
    /// <param name="now">The current time.</param>
    /// <returns>Zero or more warnings, staleness/offline first.</returns>
    public static List<StationWarning> Warnings(DateTimeOffset? latestReading, StationStatus? status, DateTimeOffset now)
    {
        var result = new List<StationWarning>();
        if (latestReading is { } latest && now - latest > StaleThreshold(status))
        {
            result.Add(new StationWarning(StationWarningKind.Stale, Since: latest));
        }
        else if (status is { IsOnline: false })
        {
            result.Add(new StationWarning(StationWarningKind.Offline));
        }
        if (status is { IsBatteryLow: true })
        {
            result.Add(new StationWarning(StationWarningKind.BatteryLow, BatteryPercent: status.BatteryPercent));
        }
        return result;
    }

    /// <summary>Human-readable text for one warning.</summary>
    /// <param name="warning">The warning.</param>
    /// <param name="now">The current time, for "… ago".</param>
    /// <returns>e.g. "No new readings from the station since 2:05 PM (2 hr, 10 min ago)."</returns>
    public static string Message(StationWarning warning, DateTimeOffset now)
    {
        switch (warning.Kind)
        {
            case StationWarningKind.Stale:
                var since = warning.Since ?? now;
                var ago = now - since;
                var agoText = ago.TotalDays >= 1
                    ? Loc.F("{0} day, {1} hr", (int)ago.TotalDays, ago.Hours)
                    : ago.TotalHours >= 1 ? Loc.F("{0} hr, {1} min", (int)ago.TotalHours, ago.Minutes) : Loc.F("{0} min", ago.Minutes);
                var local = since.ToLocalTime();
                var when = local.Date == now.ToLocalTime().Date ? local.ToString("t") : local.ToString("g");
                return Loc.F("No new readings from the station since {0} ({1} ago).", when, agoText);
            case StationWarningKind.Offline:
                return Loc.T("SenseCAP reports the station as offline.");
            default:
                return warning.BatteryPercent is { } percent
                    ? Loc.F("The station's battery is low ({0}%).", percent)
                    : Loc.T("The station's battery is low.");
        }
    }
}
