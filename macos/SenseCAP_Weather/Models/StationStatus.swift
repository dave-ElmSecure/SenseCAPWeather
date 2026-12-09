import Foundation

/// The station's own health, as SenseCAP reports it
/// (`view_device_running_status`) — fetched alongside the readings for the
/// dashboard's "station not reporting" / "battery low" banner.
struct StationStatus: Equatable {
    /// Whether SenseCAP considers the station online (`online_status` 1).
    let isOnline: Bool
    /// Whether SenseCAP flags the battery as low (`battery_status` 0).
    let isBatteryLow: Bool
    /// Battery level, 0–100 (`battery_digit`), or nil if not reported.
    let batteryPercent: Int?
    /// How often the station reports, in minutes (`report_frequency`), or
    /// nil if SenseCAP doesn't know (it sends -1 or 0 then).
    let reportIntervalMinutes: Int?
}

/// One problem to warn about at the top of the dashboard.
enum StationWarning: Equatable {
    /// No new reading since this time — see `StationHealth.staleThreshold`.
    case stale(since: Date)
    /// SenseCAP reports the station offline (only raised when the readings
    /// themselves aren't stale yet, so the two never both show).
    case offline
    /// SenseCAP reports the station's battery as low; carries the level
    /// when known.
    case batteryLow(percent: Int?)

    /// SF Symbol shown beside this warning.
    var systemImage: String {
        switch self {
        case .stale, .offline: return "antenna.radiowaves.left.and.right.slash"
        case .batteryLow: return "battery.25percent"
        }
    }
}

/// Decides which `StationWarning`s apply. Mirrors
/// apache/cgi-bin/_station_status.py's `station_warnings()`.
enum StationHealth {
    /// How old the newest reading may get before the dashboard warns, in
    /// seconds: 30 minutes (six missed reports at the usual 5-minute
    /// interval), or three report intervals when the station reports less
    /// often than every 10 minutes.
    ///
    /// - Parameter status: The station's status, or nil if unknown.
    /// - Returns: The threshold in seconds.
    static func staleThreshold(for status: StationStatus?) -> TimeInterval {
        let interval = TimeInterval(status?.reportIntervalMinutes ?? 0) * 60
        return max(30 * 60, interval * 3)
    }

    /// The warnings to show right now.
    ///
    /// - Parameters:
    ///   - latestReading: Time of the newest reading on the dashboard, or nil
    ///     if there are none yet (no staleness warning then — the dashboard
    ///     already says there are no readings).
    ///   - status: The station's SenseCAP status, or nil if that fetch hasn't
    ///     succeeded (no offline/battery warnings then).
    ///   - now: The current time.
    /// - Returns: Zero or more warnings, staleness/offline first.
    static func warnings(latestReading: Date?, status: StationStatus?, now: Date) -> [StationWarning] {
        var result: [StationWarning] = []
        if let latest = latestReading, now.timeIntervalSince(latest) > staleThreshold(for: status) {
            result.append(.stale(since: latest))
        } else if let status, !status.isOnline {
            result.append(.offline)
        }
        if let status, status.isBatteryLow {
            result.append(.batteryLow(percent: status.batteryPercent))
        }
        return result
    }

    /// Human-readable text for one warning.
    ///
    /// - Parameters:
    ///   - warning: The warning.
    ///   - now: The current time, for "… ago".
    /// - Returns: e.g. "No new readings since 2:05 PM (2 hr, 10 min ago)."
    static func message(for warning: StationWarning, now: Date) -> String {
        switch warning {
        case .stale(let since):
            let formatter = DateComponentsFormatter()
            formatter.allowedUnits = since.distance(to: now) >= 86_400 ? [.day, .hour] : [.hour, .minute]
            formatter.unitsStyle = .short
            formatter.maximumUnitCount = 2
            let ago = formatter.string(from: since, to: now) ?? ""
            let when = Calendar.current.isDate(since, inSameDayAs: now)
                ? since.formatted(date: .omitted, time: .shortened)
                : since.formatted(date: .abbreviated, time: .shortened)
            return String(localized: "No new readings from the station since \(when) (\(ago) ago).",
                          comment: "Station-health banner. First value: time of the last reading; second: how long ago, e.g. \"2 hr, 10 min\"")
        case .offline:
            return String(localized: "SenseCAP reports the station as offline.")
        case .batteryLow(let percent):
            return percent.map { String(localized: "The station's battery is low (\($0)%).") }
                ?? String(localized: "The station's battery is low.")
        }
    }
}
