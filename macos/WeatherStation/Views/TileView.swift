import SwiftUI

/// One stat tile — icon, label, value, and a couple of special cases
/// (rotating compass needle for wind direction, risk badge for UV index).
/// Mirrors render_tile() in apache/cgi-bin/current_weather.py.
struct TileView: View {
    /// The reading this tile displays.
    let reading: Reading

    /// Display metadata (label/unit/icon) for `reading`'s measurement.
    private var info: MeasurementInfo.Info { MeasurementInfo.info(for: reading.measurementID) }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ZStack {
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(Color.accentColor.opacity(0.14))
                    .frame(width: 40, height: 40)
                Image(systemName: info.systemImage)
                    .foregroundStyle(Color.accentColor)
                    .rotationEffect(rotationForCompass)
            }

            Text(info.label)
                .font(.subheadline)
                .foregroundStyle(.secondary)

            Text(reading.display)
                .font(.title3)
                .fontWeight(.semibold)
                .lineLimit(1)
                .minimumScaleFactor(0.7)

            if reading.measurementID == "4104" {
                Text(MeasurementInfo.compassLabel(forDegrees: reading.value))
                    .font(.caption)
                    .foregroundStyle(.tertiary)
            } else if reading.measurementID == "4190" {
                let risk = MeasurementInfo.uvRisk(forIndex: reading.value)
                SeverityBadge(text: risk.rawValue, severity: risk.severity)
            }

            Spacer(minLength: 0)
        }
        .padding(16)
        .frame(maxWidth: .infinity, minHeight: TileMetrics.height, alignment: .topLeading)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .strokeBorder(.separator, lineWidth: 1)
        )
        .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
    }

    /// Rotation applied to the tile's icon — only Wind Direction (4104)
    /// rotates, spun by the raw bearing value; every other measurement is
    /// unrotated.
    private var rotationForCompass: Angle {
        guard reading.measurementID == "4104" else { return .zero }
        return .degrees(reading.value)
    }
}

#Preview {
    LazyVGrid(columns: [GridItem(.adaptive(minimum: 150))], spacing: 12) {
        TileView(reading: Reading(measurementID: "4097", label: "Air Temperature", unit: "°C", value: 25.6, display: "25.6 °C / 78.1 °F", time: .now))
        TileView(reading: Reading(measurementID: "4104", label: "Wind Direction", unit: "°", value: 300, display: "300 °", time: .now))
        TileView(reading: Reading(measurementID: "4190", label: "UV Index", unit: "", value: 7.2, display: "7.2", time: .now))
    }
    .padding()
}
