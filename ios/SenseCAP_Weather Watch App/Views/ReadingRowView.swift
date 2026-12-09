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
    /// This measurement's last-24-hours low/high in SenseCAP's raw unit,
    /// shown under the value — nil for no line (not fetched yet, the fetch
    /// failed, or a measurement that never gets one, like Wind Direction:
    /// see `SenseCAPClient.extremesExcludedMeasurementIDs`).
    var extremes: ValueRange? = nil
    /// This measurement's 3-hour trend (raw unit) — only Temperature and
    /// Barometric Pressure get one (see `Trend`); nil for no line.
    var trend: ValueTrend? = nil
    /// The feels-like temperature in °C (see `FeelsLike`) — only for the Air
    /// Temperature row, and only when wind chill or heat index applies.
    var feelsLikeC: Double? = nil

    /// The unit preferences pushed from the paired iPhone app (it has the
    /// picker; this app just receives — see README.md and
    /// WatchConnectivityManager.swift). Same `@AppStorage`-same-key
    /// pattern as ios/'s TileView, so this row's formatted value updates
    /// immediately as soon as the phone pushes a new preference.
    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.pressure) private var pressureUnit = UnitPreferenceKeys.defaultPressure
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed

    /// Display metadata (label/unit/icon) for `reading`'s measurement.
    private var info: MeasurementInfo.Info { MeasurementInfo.info(for: reading.measurementID) }

    /// `reading`'s value, formatted per the currently-selected unit
    /// preferences (computed here rather than stored on `Reading` itself,
    /// so it stays live as those preferences change).
    private var display: String { format(reading.value) }

    /// Formats one raw value of this row's measurement exactly like its
    /// main value (current unit preferences, rain to one decimal place) —
    /// shared by `display` and the low/high line.
    ///
    /// - Parameter value: A raw value in SenseCAP's unit for this measurement.
    /// - Returns: The display string, e.g. "72.3 °F".
    private func format(_ value: Double) -> String {
        ReadingFormatter.displayString(
            measurementID: reading.measurementID, value: value, unit: reading.unit,
            preferences: UnitPreferences(temperature: temperatureUnit, pressure: pressureUnit, speed: speedUnit)
        )
    }

    /// `format(_:)` without its unit — just the number ("72.3"), for the
    /// low/high line. Twice "25.4 mm/hour" doesn't fit a watch row, and the
    /// value right above already shows the unit (the same choice the
    /// Indicator's narrow tiles make). `ReadingFormatter.displayString`
    /// always puts the unit after the number's first space, if at all.
    ///
    /// - Parameter value: A raw value in SenseCAP's unit for this measurement.
    /// - Returns: The converted, formatted number, e.g. "72.3".
    private func numberOnly(_ value: Double) -> String {
        String(format(value).prefix { $0 != " " })
    }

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

                Text(display)
                    .font(.body.weight(.semibold))
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)

                if let extremes {
                    ExtremesLine(low: numberOnly(extremes.min), high: numberOnly(extremes.max))
                }

                if let trend {
                    Label(Trend.displayString(of: trend, measurementID: reading.measurementID, unit: reading.unit,
                                              preferences: UnitPreferences(temperature: temperatureUnit,
                                                                           pressure: pressureUnit, speed: speedUnit)),
                          systemImage: Trend.direction(of: trend, measurementID: reading.measurementID).systemImage)
                        .labelStyle(CompactLabelStyle())
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                }

                if let feelsLikeC {
                    Text("Feels like \(format(feelsLikeC))")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                }

                if reading.measurementID == "4104" {
                    Text(MeasurementInfo.localizedCompassPoint(MeasurementInfo.compassLabel(forDegrees: reading.value)))
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                } else if reading.measurementID == "4190" {
                    let risk = MeasurementInfo.uvRisk(forIndex: reading.value)
                    SeverityBadge(text: risk.label, severity: risk.severity)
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

/// A row's "↓ low  ↑ high" line for the last 24 hours — the watch
/// counterpart of ios/'s `ExtremesLine`, at the watch's caption2 size.
/// Shared by ReadingRowView and AirQualityRowView.
struct ExtremesLine: View {
    /// The already-formatted 24-hour low, e.g. "36.1".
    let low: String
    /// The already-formatted 24-hour high, e.g. "50.2".
    let high: String

    var body: some View {
        HStack(spacing: 6) {
            Label(low, systemImage: "arrow.down")
            Label(high, systemImage: "arrow.up")
        }
        .labelStyle(CompactLabelStyle())
        .font(.caption2)
        .foregroundStyle(.secondary)
        .lineLimit(1)
        .minimumScaleFactor(0.7)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("24-hour low \(low), high \(high)")
    }
}

/// A `Label` style with the icon and text tightly spaced (2pt) — the
/// default style's wider gap makes ExtremesLine too long for a watch row.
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
    List {
        ReadingRowView(reading: Reading(measurementID: "4097", label: "Temperature", unit: "°C", value: 25.6, time: .now),
                       extremes: ValueRange(min: 18.2, max: 27.9))
        ReadingRowView(reading: Reading(measurementID: "4190", label: "UV Index", unit: "", value: 7.2, time: .now))
    }
}
