import SwiftUI

/// The watch's compact Sun & Moon row: sunrise/sunset, moonrise/moonset and
/// the phase, from the station's SenseCAP position — the same figures as
/// ios/'s SunMoonCard, laid out as a List row like ReadingRowView.
struct SunMoonRowView: View {
    /// The station's position.
    let position: DevicePosition

    var body: some View {
        TimelineView(.periodic(from: .now, by: 60)) { context in
            let s = Astronomy.summary(latitude: position.latitude, longitude: position.longitude, now: context.date)
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: "sun.horizon")
                    .foregroundStyle(Color.accentColor)
                    .frame(width: 20)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Sun & Moon").font(.caption2).foregroundStyle(.secondary)
                    Text("\u{2191} \(Self.clock(s.sun.rise, s.sun))  \u{2193} \(Self.clock(s.sun.set, s.sun))")
                        .font(.body.weight(.semibold)).monospacedDigit()
                    Text("Moon \u{2191} \(Self.clock(s.moon.rise, s.moon))  \u{2193} \(Self.clock(s.moon.set, s.moon))")
                        .font(.caption2).monospacedDigit()
                    Text("\(s.phase.name), \(Int((s.phase.illumination * 100).rounded()))% lit")
                        .font(.caption2).foregroundStyle(.secondary)
                }
            }
        }
    }

    /// A rise/set time, or "up"/"down"/"—" when there isn't one today.
    static func clock(_ date: Date?, _ body: Astronomy.RiseSet) -> String {
        if let date { return date.formatted(date: .omitted, time: .shortened) }
        if body.upAllDay { return String(localized: "up", comment: "Sun/Moon: above the horizon all day") }
        if body.downAllDay { return String(localized: "down", comment: "Sun/Moon: below the horizon all day") }
        return "\u{2014}"
    }
}
