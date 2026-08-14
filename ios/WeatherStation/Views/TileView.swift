import SwiftUI

/// One stat tile — icon, label, value, and a couple of special cases
/// (rotating compass needle for wind direction, risk badge for UV index).
/// Mirrors render_tile() in apache/cgi-bin/current_weather.py.
struct TileView: View {
    let reading: Reading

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
                uvBadge
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .strokeBorder(.separator, lineWidth: 1)
        )
        .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
    }

    private var rotationForCompass: Angle {
        guard reading.measurementID == "4104" else { return .zero }
        return .degrees(reading.value)
    }

    private var uvBadge: some View {
        let risk = MeasurementInfo.uvRisk(forIndex: reading.value)
        return Text(risk.rawValue)
            .font(.caption2.weight(.semibold))
            .padding(.horizontal, 9)
            .padding(.vertical, 2)
            .background(color(for: risk.severity), in: Capsule())
            .foregroundStyle(textColor(for: risk.severity))
    }

    private func color(for severity: MeasurementInfo.UVRisk.Severity) -> Color {
        switch severity {
        case .good: return Color(red: 0.047, green: 0.639, blue: 0.047) // #0ca30c
        case .warning: return Color(red: 0.980, green: 0.698, blue: 0.098) // #fab219
        case .serious: return Color(red: 0.925, green: 0.514, blue: 0.353) // #ec835a
        case .critical: return Color(red: 0.816, green: 0.231, blue: 0.231) // #d03b3b
        }
    }

    private func textColor(for severity: MeasurementInfo.UVRisk.Severity) -> Color {
        switch severity {
        case .good, .critical: return .white
        case .warning, .serious: return Color(red: 0.102, green: 0.102, blue: 0.098) // #1a1a19
        }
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
