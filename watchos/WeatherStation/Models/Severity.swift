import Foundation

/// The four status-severity levels shared by every risk-tier badge in this
/// app (UV Index, Air Quality) — matches the badge palette (good/warning/
/// serious/critical) in apache/cgi-bin/current_weather.py. Kept as a plain
/// enum (no SwiftUI import) — Views/SeverityBadge.swift maps it to color.
enum Severity {
    case good, warning, serious, critical
}
