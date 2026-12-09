import Foundation

/// How severe a National Weather Service alert is, per its CAP `severity`
/// field. Declared most to least severe, so the raw order is the sort order.
/// Kept free of SwiftUI — Views/NWSAlertViews.swift maps it to a colour.
enum NWSAlertSeverity: Int, Sendable, Comparable, CaseIterable {
    /// Extraordinary threat to life or property ("Extreme").
    case extreme = 0
    /// Significant threat to life or property ("Severe").
    case severe = 1
    /// Possible threat to life or property ("Moderate").
    case moderate = 2
    /// Minimal to no known threat ("Minor").
    case minor = 3
    /// NWS gave no severity, or one this app doesn't recognise.
    case unknown = 4

    /// Maps NWS's `severity` string.
    ///
    /// - Parameter text: "Extreme", "Severe", "Moderate", "Minor", or
    ///   anything else (including nil).
    /// - Returns: The matching case, or `.unknown`.
    init(nwsText text: String?) {
        switch text {
        case "Extreme": self = .extreme
        case "Severe": self = .severe
        case "Moderate": self = .moderate
        case "Minor": self = .minor
        default: self = .unknown
        }
    }

    /// NWS's own word for this severity, for display ("Severe"),
    /// translated into the user's language.
    var label: String {
        switch self {
        case .extreme: return String(localized: "Extreme", comment: "NWS alert severity")
        case .severe: return String(localized: "Severe", comment: "NWS alert severity")
        case .moderate: return String(localized: "Moderate", comment: "NWS alert severity")
        case .minor: return String(localized: "Minor", comment: "NWS alert severity")
        case .unknown: return String(localized: "Unknown", comment: "NWS alert severity")
        }
    }

    static func < (lhs: Self, rhs: Self) -> Bool { lhs.rawValue < rhs.rawValue }
}

/// One National Weather Service alert (watch, warning, advisory or
/// statement) in force for the station's position — mirrors
/// apache/cgi-bin/_nws_alerts.py's normalized alert dict. Built by
/// `NWSAlert.normalize(_:now:)` from api.weather.gov's /alerts/active
/// response; fetched by NWSAlertsClient.
struct NWSAlert: Identifiable, Equatable, Sendable {
    /// NWS's alert id (a URN), or "<event>|<headline>" if NWS gave none —
    /// unique within one normalized list, since those pairs are de-duplicated.
    let id: String
    /// The event name, e.g. "Wind Advisory". Never empty.
    let event: String
    /// NWS's one-line headline, e.g. "Wind Advisory issued December 8 at
    /// 2:00PM PST by NWS Seattle WA"; may be "".
    let headline: String
    /// How severe it is.
    let severity: NWSAlertSeverity
    /// When it takes effect (`onset`, else `effective`), or nil if neither parsed.
    let starts: Date?
    /// When it ends (`ends`, else `expires`), or nil if neither parsed.
    let ends: Date?
    /// The issuing office, e.g. "NWS Seattle WA"; may be "".
    let sender: String
    /// The affected zones, e.g. "Western Whatcom County"; may be "".
    let area: String
    /// What's happening, re-flowed into paragraphs (see `reflow(_:)`); may be "".
    let description: String
    /// What to do, re-flowed the same way; may be "".
    let instruction: String

    /// Joins NWS's hard-wrapped lines into paragraphs — the same algorithm
    /// as _nws_alerts.py's reflow(): split into lines, trim each; an empty
    /// line ends a paragraph; each paragraph is its lines joined by single
    /// spaces, whitespace runs collapsed; paragraphs joined by a blank line.
    ///
    /// - Parameter text: NWS description/instruction text, or nil.
    /// - Returns: The re-flowed text; "" for nil/empty/whitespace-only.
    static func reflow(_ text: String?) -> String {
        guard let text, !text.isEmpty else { return "" }
        var paragraphs: [String] = []
        var current: [String] = []
        let normalized = text.replacingOccurrences(of: "\r\n", with: "\n").replacingOccurrences(of: "\r", with: "\n")
        for rawLine in normalized.split(separator: "\n", omittingEmptySubsequences: false) {
            let line = rawLine.split(whereSeparator: { $0 == " " || $0 == "\t" }).joined(separator: " ")
            if !line.isEmpty {
                current.append(line)
            } else if !current.isEmpty {
                paragraphs.append(current.joined(separator: " "))
                current = []
            }
        }
        if !current.isEmpty { paragraphs.append(current.joined(separator: " ")) }
        return paragraphs.joined(separator: "\n\n")
    }

    /// Turns an /alerts/active response body into display-ready alerts —
    /// the same rules as _nws_alerts.py's normalize_alerts(): drops
    /// cancellations, alerts with no event name, and alerts already ended;
    /// keeps only the first of any with the same event and headline; sorts
    /// most severe first, then earliest start (no start sorts last).
    ///
    /// - Parameters:
    ///   - data: The raw response body (GeoJSON). Anything unparseable gives [].
    ///   - now: The current time, for dropping ended alerts. Tests pass a fixed value.
    /// - Returns: The alerts, possibly empty.
    static func normalize(_ data: Data, now: Date = Date()) -> [NWSAlert] {
        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let features = root["features"] as? [Any]
        else { return [] }

        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        func date(_ value: Any?) -> Date? { (value as? String).flatMap { formatter.date(from: $0) } }
        func text(_ value: Any?) -> String { ((value as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines) }

        var alerts: [NWSAlert] = []
        var seen = Set<String>()
        for case let feature as [String: Any] in features {
            guard let props = feature["properties"] as? [String: Any] else { continue }
            if props["messageType"] as? String == "Cancel" { continue }
            let event = text(props["event"])
            guard !event.isEmpty else { continue }
            let ends = date(props["ends"]) ?? date(props["expires"])
            if let ends, ends <= now { continue }
            let headline = text(props["headline"])
            guard seen.insert(event + "\u{1F}" + headline).inserted else { continue }
            alerts.append(NWSAlert(
                id: (props["id"] as? String) ?? (feature["id"] as? String) ?? "\(event)|\(headline)",
                event: event,
                headline: headline,
                severity: NWSAlertSeverity(nwsText: props["severity"] as? String),
                starts: date(props["onset"]) ?? date(props["effective"]),
                ends: ends,
                sender: text(props["senderName"]),
                area: text(props["areaDesc"]),
                description: reflow(props["description"] as? String),
                instruction: reflow(props["instruction"] as? String)
            ))
        }
        // A stable sort, so equal-ranked alerts keep NWS's order.
        return alerts.enumerated().sorted { lhs, rhs in
            let (a, b) = (lhs.element, rhs.element)
            if a.severity != b.severity { return a.severity < b.severity }
            let aStart = a.starts ?? .distantFuture
            let bStart = b.starts ?? .distantFuture
            if aStart != bStart { return aStart < bStart }
            return lhs.offset < rhs.offset
        }.map(\.element)
    }
}
