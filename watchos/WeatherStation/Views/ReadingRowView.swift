import SwiftUI

/// One stat row — icon, label, value, and the same couple of special cases
/// as ios/'s TileView (rotating compass needle for wind direction, risk
/// badge for UV index). A List row instead of a grid tile: a watch face has
/// no room for TileView's two-up grid, so DashboardView lays these out as a
/// single scrollable column instead. Mirrors render_tile() in
/// apache/cgi-bin/current_weather.py, same as TileView.
struct ReadingRowView: View {
    /// The reading this row displays.
    let reading: Reading

    /// Display metadata (label/unit/icon) for `reading`'s measurement.
    private var info: MeasurementInfo.Info { MeasurementInfo.info(for: reading.measurementID) }

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: info.systemImage)
                .foregroundStyle(Color.accentColor)
                .frame(width: 20)
                .rotationEffect(rotationForCompass)

            VStack(alignment: .leading, spacing: 2) {
                Text(info.label)
                    .font(.caption2)
                    .foregroundStyle(.secondary)

                Text(reading.display)
                    .font(.body.weight(.semibold))
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)

                if reading.measurementID == "4104" {
                    Text(MeasurementInfo.compassLabel(forDegrees: reading.value))
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                } else if reading.measurementID == "4190" {
                    let risk = MeasurementInfo.uvRisk(forIndex: reading.value)
                    SeverityBadge(text: risk.rawValue, severity: risk.severity)
                }
            }
        }
    }

    /// Rotation applied to the row's icon — only Wind Direction (4104)
    /// rotates, spun by the raw bearing value; every other measurement is
    /// unrotated.
    private var rotationForCompass: Angle {
        guard reading.measurementID == "4104" else { return .zero }
        return .degrees(reading.value)
    }
}

#Preview {
    List {
        ReadingRowView(reading: Reading(measurementID: "4097", label: "Air Temperature", unit: "°C", value: 25.6, display: "25.6 °C / 78.1 °F", time: .now))
        ReadingRowView(reading: Reading(measurementID: "4190", label: "UV Index", unit: "", value: 7.2, display: "7.2", time: .now))
    }
}
