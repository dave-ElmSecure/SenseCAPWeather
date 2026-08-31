import SwiftUI

/// Same 4-color palette as the `.badge` CSS classes in
/// apache/cgi-bin/current_weather.py (hex values match exactly).
extension Severity {
    /// The badge's background color for this severity tier.
    var badgeColor: Color {
        switch self {
        case .good: return Color(red: 0.047, green: 0.639, blue: 0.047) // #0ca30c
        case .warning: return Color(red: 0.980, green: 0.698, blue: 0.098) // #fab219
        case .serious: return Color(red: 0.925, green: 0.514, blue: 0.353) // #ec835a
        case .critical: return Color(red: 0.816, green: 0.231, blue: 0.231) // #d03b3b
        }
    }

    /// The badge's text color for this severity tier, chosen for contrast
    /// against `badgeColor`.
    var badgeTextColor: Color {
        switch self {
        case .good, .critical: return .white
        case .warning, .serious: return Color(red: 0.102, green: 0.102, blue: 0.098) // #1a1a19
        }
    }
}

/// Small colored pill — mirrors the `.badge` CSS class on current_weather.py's
/// tiles (UV Index risk tier, Air Quality risk tier).
struct SeverityBadge: View {
    /// The label text shown inside the pill (e.g. "Moderate").
    let text: String
    /// Determines the pill's background/text color.
    let severity: Severity

    var body: some View {
        Text(text)
            .font(.caption2.weight(.semibold))
            .padding(.horizontal, 9)
            .padding(.vertical, 2)
            .background(severity.badgeColor, in: Capsule())
            .foregroundStyle(severity.badgeTextColor)
    }
}
