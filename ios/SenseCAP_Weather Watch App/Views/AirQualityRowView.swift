import SwiftUI

/// Mirrors render_air_quality_tile() in apache/cgi-bin/current_weather.py —
/// same content as ios/'s AirQualityTileView, laid out as a List row like
/// ReadingRowView instead of a grid tile.
struct AirQualityRowView: View {
    /// The current air-quality reading to display.
    let reading: AirQualityReading
    /// The last 24 hours' hourly AQI low/high, shown under the value — nil
    /// for no line (not fetched yet, or the fetch failed).
    var extremes: ValueRange? = nil

    /// EPA risk tier for `reading.aqi`, driving the badge's label/color.
    private var risk: AQIRisk { AQIRisk.tier(forAQI: reading.aqi) }

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: "aqi.medium")
                .foregroundStyle(Color.accentColor)
                .frame(width: 20)

            VStack(alignment: .leading, spacing: 2) {
                Text("Air Quality")
                    .font(.caption2)
                    .foregroundStyle(.secondary)

                Text("\(reading.aqi)")
                    .font(.body.weight(.semibold))

                if let extremes {
                    ExtremesLine(low: "\(Int(extremes.min.rounded()))", high: "\(Int(extremes.max.rounded()))")
                }

                SeverityBadge(text: risk.rawValue, severity: risk.severity)

                if let pm25 = reading.pm2_5 {
                    Text("PM2.5 \(pm25, specifier: "%.1f") µg/m³")
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                }
            }
        }
    }
}

#Preview {
    List {
        AirQualityRowView(reading: AirQualityReading(aqi: 62, pm2_5: 14.7, pm10: 15.3, time: .now))
    }
}
