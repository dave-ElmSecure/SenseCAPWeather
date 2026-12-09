import SwiftUI

/// The watch's compact Derived row: heat index, wind chill, today's degree
/// days and ET₀ — the same figures as ios/'s DerivedCard (minus the
/// month-to-date totals, which need the phone's records store).
struct DerivedRowView: View {
    /// Current raw values keyed by measurement_id.
    let values: [String: Double]
    /// Temperature's 24-hour range, °C.
    let temperatureRange: ValueRange?
    /// Station latitude (for ET₀), or nil.
    let latitude: Double?

    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature

    /// A °C value in the chosen unit.
    private func temperature(_ c: Double?) -> String {
        guard let c else { return "\u{2014}" }
        return String(format: "%.1f %@", temperatureUnit.convert(celsius: c), temperatureUnit.symbol)
    }

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: "function")
                .foregroundStyle(Color.accentColor)
                .frame(width: 20)
            VStack(alignment: .leading, spacing: 2) {
                Text("Derived").font(.caption2).foregroundStyle(.secondary)
                Text("Heat index \(temperature(DerivedValues.heatIndexC(airC: values["4097"], humidity: values["4098"])))")
                    .font(.caption2)
                Text("Wind chill \(temperature(DerivedValues.windChillC(airC: values["4097"], windMetersPerSecond: values["4105"])))")
                    .font(.caption2)
                if let range = temperatureRange {
                    let dd = DerivedValues.degreeDays(minC: range.min, maxC: range.max)
                    let scale = temperatureUnit == .fahrenheit ? 1.8 : 1.0
                    Text("HDD \(String(format: "%.1f", dd.heating * scale)) · CDD \(String(format: "%.1f", dd.cooling * scale))",
                         comment: "Heating and cooling degree days, abbreviated")
                        .font(.caption2)
                    if let latitude {
                        let doy = Calendar.current.ordinality(of: .day, in: .year, for: Date()) ?? 1
                        let et0 = DerivedValues.hargreavesET0(minC: range.min, maxC: range.max, latitude: latitude, dayOfYear: doy)
                        Text("ET\u{2080} \(String(format: "%.1f", et0)) mm/day",
                             comment: "Reference evapotranspiration, millimetres per day")
                            .font(.caption2)
                    }
                }
            }
        }
    }
}
