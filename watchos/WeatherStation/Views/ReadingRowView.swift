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

    /// The unit preferences pushed from the paired iPhone app (it has the
    /// picker; this app just receives — see watchos/README.md and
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
    private var display: String {
        ReadingFormatter.displayString(
            measurementID: reading.measurementID, value: reading.value, unit: reading.unit,
            preferences: UnitPreferences(temperature: temperatureUnit, pressure: pressureUnit, speed: speedUnit)
        )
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
        ReadingRowView(reading: Reading(measurementID: "4097", label: "Air Temperature", unit: "°C", value: 25.6, time: .now))
        ReadingRowView(reading: Reading(measurementID: "4190", label: "UV Index", unit: "", value: 7.2, time: .now))
    }
}
