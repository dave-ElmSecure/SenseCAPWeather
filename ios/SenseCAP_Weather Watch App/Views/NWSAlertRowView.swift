import SwiftUI

extension NWSAlertSeverity {
    /// The row colour for this severity — the same palette as ios/'s
    /// NWSAlertViews.swift and the web dashboard: purple, red, orange,
    /// yellow, grey from Extreme down to Unknown.
    var color: Color {
        switch self {
        case .extreme: return .purple
        case .severe: return .red
        case .moderate: return .orange
        case .minor: return .yellow
        case .unknown: return .gray
        }
    }
}

/// One National Weather Service alert as a compact list row — the event
/// name in its severity colour and when it ends — that opens the full text.
/// The watch's counterpart to ios/'s NWSAlertBanner.
struct NWSAlertRowView: View {
    /// The alert to show.
    let nwsAlert: NWSAlert

    var body: some View {
        NavigationLink {
            NWSAlertDetailView(nwsAlert: nwsAlert)
        } label: {
            VStack(alignment: .leading, spacing: 2) {
                Label(nwsAlert.event, systemImage: "exclamationmark.triangle.fill")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(nwsAlert.severity.color)
                if let ends = nwsAlert.ends {
                    Text("Until \(ends.formatted(.dateTime.weekday(.abbreviated).hour().minute()))")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                }
            }
        }
        .listRowBackground(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .fill(nwsAlert.severity.color.opacity(0.18))
        )
        .accessibilityLabel("\(nwsAlert.severity.label) alert: \(nwsAlert.event)")
    }
}

/// The full text of one alert, scrollable: severity, times, area,
/// description, what to do, and the issuing office.
struct NWSAlertDetailView: View {
    /// The alert to show.
    let nwsAlert: NWSAlert

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 8) {
                Text(nwsAlert.severity.label)
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(nwsAlert.severity.color)
                if let starts = nwsAlert.starts {
                    Text("From \(starts.formatted(.dateTime.weekday(.abbreviated).hour().minute()))")
                        .font(.caption2).foregroundStyle(.secondary)
                }
                if let ends = nwsAlert.ends {
                    Text("Until \(ends.formatted(.dateTime.weekday(.abbreviated).hour().minute()))")
                        .font(.caption2).foregroundStyle(.secondary)
                }
                if !nwsAlert.area.isEmpty {
                    Text(nwsAlert.area).font(.caption2).foregroundStyle(.secondary)
                }
                ForEach(Array(paragraphs.enumerated()), id: \.offset) { _, paragraph in
                    Text(paragraph).font(.footnote)
                }
                if !nwsAlert.sender.isEmpty {
                    Text("Issued by \(nwsAlert.sender)").font(.caption2).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle(nwsAlert.event)
    }

    /// The description's paragraphs, then "What to do:" and the
    /// instruction's, each from `NWSAlert.reflow` output ("\n\n"-separated).
    private var paragraphs: [String] {
        var result = nwsAlert.description.isEmpty ? [] : nwsAlert.description.components(separatedBy: "\n\n")
        if !nwsAlert.instruction.isEmpty {
            result.append(String(localized: "What to do:", comment: "Heading before an NWS alert's instructions"))
            result += nwsAlert.instruction.components(separatedBy: "\n\n")
        }
        return result
    }
}
