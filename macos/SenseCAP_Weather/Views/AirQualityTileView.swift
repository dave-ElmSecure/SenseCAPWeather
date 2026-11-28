import SwiftUI

/// Mirrors render_air_quality_tile() in apache/cgi-bin/current_weather.py —
/// same tile chrome as TileView, driven by AirQualityReading instead of a
/// SenseCAP Reading, since air quality isn't a SenseCAP measurement.
struct AirQualityTileView: View {
    /// The current air-quality reading to display.
    let reading: AirQualityReading
    /// The AQI's lowest/highest value over the last 24 hours, shown as a
    /// "↓ low ↑ high" line under the value, or nil to leave it off.
    var extremes: ValueRange? = nil

    /// EPA risk tier for `reading.aqi`, driving the badge's label/color.
    private var risk: AQIRisk { AQIRisk.tier(forAQI: reading.aqi) }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ZStack {
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(Color.accentColor.opacity(0.14))
                    .frame(width: 40, height: 40)
                Image(systemName: "aqi.medium")
                    .foregroundStyle(Color.accentColor)
            }

            Text("Air Quality")
                .font(.subheadline)
                .foregroundStyle(.secondary)

            Text("\(reading.aqi)")
                .font(.title3)
                .fontWeight(.semibold)

            if let extremes {
                ExtremesLine(low: "\(Int(extremes.min.rounded()))", high: "\(Int(extremes.max.rounded()))")
            }

            SeverityBadge(text: risk.rawValue, severity: risk.severity)

            if let pm25 = reading.pm2_5 {
                Text("PM2.5 \(pm25, specifier: "%.1f") µg/m³")
                    .font(.caption)
                    .foregroundStyle(.tertiary)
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
}

#Preview {
    AirQualityTileView(reading: AirQualityReading(aqi: 62, pm2_5: 14.7, pm10: 15.3, time: .now))
        .frame(width: 170)
        .padding()
}
