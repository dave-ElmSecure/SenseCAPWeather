import SwiftUI

/// One stat tile — icon, label, value, and a couple of special cases
/// (rotating compass needle for wind direction, risk badge for UV index).
/// Mirrors render_tile() in apache/cgi-bin/current_weather.py.
struct TileView: View {
    /// The reading this tile displays.
    let reading: Reading
    /// This measurement's lowest/highest value over the last 24 hours (raw
    /// unit, like `reading.value`), shown as a "↓ low ↑ high" line under
    /// the value — or nil to leave that line off (not loaded yet, the
    /// fetch failed, or a measurement it's never shown for; see
    /// `SenseCAPClient.extremesExcludedMeasurementIDs`).
    var extremes: ValueRange? = nil
    /// This measurement's 3-hour trend (raw unit), shown as an arrow plus
    /// "+1.2 hPa in 3h" — nil for no trend line (only Temperature and
    /// Barometric Pressure get one; see `Trend`).
    var trend: ValueTrend? = nil
    /// The feels-like temperature in °C (see `FeelsLike`) — only ever set
    /// for the Temperature tile, and only when wind chill or heat index
    /// applies; nil for no line.
    var feelsLikeC: Double? = nil

    /// The user's currently-selected display units (Settings menu on
    /// DashboardView) — declared here (not just there) so this tile's
    /// formatted value updates immediately when a preference changes,
    /// the same `@AppStorage`-same-key pattern this app already uses for
    /// "appTheme".
    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.pressure) private var pressureUnit = UnitPreferenceKeys.defaultPressure
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed

    /// Display metadata (label/unit/icon) for `reading`'s measurement.
    private var info: MeasurementInfo.Info { MeasurementInfo.info(for: reading.measurementID) }

    /// `reading`'s value, formatted per the currently-selected unit
    /// preferences (computed here rather than stored on `Reading` itself,
    /// so it stays live as those preferences change).
    private var display: String {
        ReadingFormatter.displayString(
            measurementID: reading.measurementID, value: reading.value, unit: reading.unit,
            preferences: UnitPreferences(temperature: temperatureUnit, pressure: pressureUnit, speed: speedUnit)
        )
    }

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

            Text(display)
                .font(.title3)
                .fontWeight(.semibold)
                .lineLimit(1)
                .minimumScaleFactor(0.7)

            // The secondary lines sit closer together than the tile's main
            // 10pt rhythm, so the Temperature tile (which can have all
            // three) still fits TileMetrics.height.
            VStack(alignment: .leading, spacing: 3) {
                if let extremes {
                    ExtremesLine(low: format(extremes.min), high: format(extremes.max))
                }
                if let trend {
                    TrendLine(
                        text: Trend.displayString(of: trend, measurementID: reading.measurementID,
                                                  unit: reading.unit, preferences: preferences),
                        direction: Trend.direction(of: trend, measurementID: reading.measurementID)
                    )
                }
                if let feelsLikeC {
                    Text("Feels like \(format(feelsLikeC))")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                }
            }

            if reading.measurementID == "4104" {
                Text(MeasurementInfo.localizedCompassPoint(MeasurementInfo.compassLabel(forDegrees: reading.value)))
                    .font(.caption)
                    .foregroundStyle(.tertiary)
            } else if reading.measurementID == "4190" {
                let risk = MeasurementInfo.uvRisk(forIndex: reading.value)
                SeverityBadge(text: risk.label, severity: risk.severity)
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

    /// Formats a raw value of this tile's measurement the same way the
    /// tile's main value is formatted (unit conversion, rain's one decimal
    /// place, etc.) — used for the 24-hour low/high line.
    ///
    /// - Parameter value: A raw value in SenseCAP's own unit (`reading.unit`).
    /// - Returns: The display string, e.g. "36.1 °F".
    private func format(_ value: Double) -> String {
        ReadingFormatter.displayString(
            measurementID: reading.measurementID, value: value, unit: reading.unit,
            preferences: preferences
        )
    }

    /// The user's current display units, as one value.
    private var preferences: UnitPreferences {
        UnitPreferences(temperature: temperatureUnit, pressure: pressureUnit, speed: speedUnit)
    }

    /// Rotation applied to the tile's icon — only Wind Direction (4104)
    /// rotates, spun by the raw bearing value; every other measurement is
    /// unrotated.
    private var rotationForCompass: Angle {
        guard reading.measurementID == "4104" else { return .zero }
        return .degrees(reading.value)
    }
}

/// A tile's "↓ low  ↑ high" line for the last 24 hours — shared by
/// TileView and AirQualityTileView so both read identically.
struct ExtremesLine: View {
    /// The already-formatted 24-hour low, e.g. "36.1 °F".
    let low: String
    /// The already-formatted 24-hour high, e.g. "50.2 °F".
    let high: String

    var body: some View {
        HStack(spacing: 8) {
            Label(low, systemImage: "arrow.down")
            Label(high, systemImage: "arrow.up")
        }
        .labelStyle(CompactLabelStyle())
        .font(.caption)
        .foregroundStyle(.secondary)
        .lineLimit(1)
        .minimumScaleFactor(0.7)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("24-hour low \(low), high \(high)")
    }
}

/// A tile's 3-hour trend line — an arrow for the direction (rising,
/// falling, steady) and the signed change, e.g. "↗ +1.2 hPa in 3h".
struct TrendLine: View {
    /// The already-formatted change, e.g. "+1.2 hPa in 3h".
    let text: String
    /// Which arrow to show.
    let direction: Trend.Direction

    var body: some View {
        Label(text, systemImage: direction.systemImage)
            .labelStyle(CompactLabelStyle())
            .font(.caption)
            .foregroundStyle(.secondary)
            .lineLimit(1)
            .minimumScaleFactor(0.7)
            .accessibilityLabel("\(accessibilityDirection), \(text)")
    }

    /// VoiceOver's word for `direction`, in the user's language.
    private var accessibilityDirection: String {
        switch direction {
        case .rising: return String(localized: "Rising", comment: "VoiceOver: a reading's 3-hour trend")
        case .falling: return String(localized: "Falling", comment: "VoiceOver: a reading's 3-hour trend")
        case .steady: return String(localized: "Steady", comment: "VoiceOver: a reading's 3-hour trend")
        }
    }
}

/// A `Label` style with the icon and text tightly spaced (2pt) — the
/// default style's wider gap makes ExtremesLine too long for a tile.
private struct CompactLabelStyle: LabelStyle {
    /// - Parameter configuration: The label's icon and title.
    /// - Returns: The icon and title side by side, 2pt apart.
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 2) {
            configuration.icon
            configuration.title
        }
    }
}

#Preview {
    LazyVGrid(columns: [GridItem(.adaptive(minimum: 150))], spacing: 12) {
        TileView(reading: Reading(measurementID: "4097", label: "Temperature", unit: "°C", value: 25.6, time: .now),
                 extremes: ValueRange(min: 18.2, max: 27.9))
        TileView(reading: Reading(measurementID: "4104", label: "Wind Direction", unit: "°", value: 300, time: .now))
        TileView(reading: Reading(measurementID: "4190", label: "UV Index", unit: "", value: 7.2, time: .now))
    }
    .padding()
}
