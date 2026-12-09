import SwiftUI

extension NWSAlertSeverity {
    /// The banner colour for this severity — the same palette as the web
    /// dashboard's NWS alerts (apache/cgi-bin/current_weather.py): purple,
    /// red, orange, yellow, grey from Extreme down to Unknown.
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

/// Formats an alert's start or end time for display, e.g. "Tue Dec 8, 10:00 PM".
///
/// - Parameter date: The time to format.
/// - Returns: Weekday, month, day and time in the device's locale and zone.
func nwsAlertTimeText(_ date: Date) -> String {
    date.formatted(.dateTime.weekday(.abbreviated).month(.abbreviated).day().hour().minute())
}

/// One alert as a tappable banner: a severity-coloured edge, the event
/// name, and when it ends. Mirrors the web dashboard's collapsed banner.
struct NWSAlertBanner: View {
    /// The alert to show.
    let nwsAlert: NWSAlert

    var body: some View {
        HStack(spacing: 10) {
            RoundedRectangle(cornerRadius: 3, style: .continuous)
                .fill(nwsAlert.severity.color)
                .frame(width: 6)
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(nwsAlert.severity.color)
            VStack(alignment: .leading, spacing: 2) {
                Text(nwsAlert.event)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(.primary)
                if let ends = nwsAlert.ends {
                    Text("Until \(nwsAlertTimeText(ends))")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right")
                .font(.caption.weight(.semibold))
                .foregroundStyle(.tertiary)
        }
        .padding(.vertical, 10)
        .padding(.trailing, 12)
        .padding(.leading, 6)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .strokeBorder(nwsAlert.severity.color.opacity(0.35), lineWidth: 1)
        )
        .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(nwsAlert.severity.label) alert: \(nwsAlert.event)")
        .accessibilityHint("Shows the full National Weather Service alert")
    }
}

/// Every alert in force as banners, each opening its details in a sheet,
/// plus a one-line note when alerts couldn't be checked. Shows nothing at
/// all when there are no alerts and no error.
struct NWSAlertsSection: View {
    /// The alerts to show, most severe first.
    let alerts: [NWSAlert]
    /// Why the last check failed, or nil — shown so a missing banner isn't
    /// mistaken for "no alerts".
    let errorMessage: String?
    /// The alert whose details sheet is open, or nil.
    @State private var selected: NWSAlert?

    var body: some View {
        if !alerts.isEmpty || errorMessage != nil {
            VStack(alignment: .leading, spacing: 8) {
                ForEach(alerts) { alert in
                    Button {
                        selected = alert
                    } label: {
                        NWSAlertBanner(nwsAlert: alert)
                    }
                    .buttonStyle(.plain)
                }
                if let errorMessage {
                    Label("Couldn't check National Weather Service alerts: \(errorMessage)",
                          systemImage: "exclamationmark.icloud")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            .sheet(item: $selected) { alert in
                NWSAlertDetailView(nwsAlert: alert)
            }
        }
    }
}

/// The full text of one alert: headline, times, area, description, what to
/// do, and the issuing office — what the web banner shows when expanded.
struct NWSAlertDetailView: View {
    /// The alert to show.
    let nwsAlert: NWSAlert
    /// Closes the sheet.
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    HStack(spacing: 8) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .foregroundStyle(nwsAlert.severity.color)
                        Text(nwsAlert.severity.label)
                            .font(.caption.weight(.semibold))
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(nwsAlert.severity.color.opacity(0.2), in: Capsule())
                    }
                    if !nwsAlert.headline.isEmpty {
                        Text(nwsAlert.headline).font(.headline)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        if let starts = nwsAlert.starts {
                            Text("From \(nwsAlertTimeText(starts))")
                        }
                        if let ends = nwsAlert.ends {
                            Text("Until \(nwsAlertTimeText(ends))")
                        }
                        if !nwsAlert.area.isEmpty {
                            Text("Area: \(nwsAlert.area)")
                        }
                    }
                    .font(.subheadline)
                    .foregroundStyle(.secondary)

                    paragraphs(nwsAlert.description)
                    if !nwsAlert.instruction.isEmpty {
                        Text("What to do").font(.headline)
                        paragraphs(nwsAlert.instruction)
                    }
                    if !nwsAlert.sender.isEmpty {
                        Text("Issued by \(nwsAlert.sender)")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding()
                .textSelection(.enabled)
            }
            .navigationTitle(nwsAlert.event)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
        #if os(macOS)
        // A macOS sheet sizes to its content, which a ScrollView doesn't have.
        .frame(minWidth: 480, idealWidth: 560, minHeight: 420, idealHeight: 560)
        #endif
    }

    /// One Text per paragraph of re-flowed NWS text.
    ///
    /// - Parameter text: Output of `NWSAlert.reflow`.
    /// - Returns: The paragraphs stacked with a little space between.
    private func paragraphs(_ text: String) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(Array(text.components(separatedBy: "\n\n").enumerated()), id: \.offset) { _, paragraph in
                Text(paragraph)
            }
        }
    }
}
