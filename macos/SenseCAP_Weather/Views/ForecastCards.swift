import SwiftUI

/// Card views shared by ForecastView (station-position forecast) and
/// LocalForecastView (device-position forecast) — both screens show the
/// same 7-Day Forecast grid / tap-a-day-for-its-24-hours sheet shape, just
/// sourced from a different position, so the presentation layer is shared
/// rather than duplicated between the two files. Unit conversion for the
/// temperature/wind values shown below lives in Models/Forecast.swift's
/// `ForecastUnitConversion` — see its doc comment.

/// The sheet opened by clicking a day in either forecast's 7-Day Forecast —
/// that single day's own 24-hour breakdown. Styled like HistoryChartView's
/// modal (NavigationStack, a "Done" button) for consistency with this app's
/// other tap-a-tile sheets. Two iOS-only pieces don't carry over, same
/// reasoning as HistoryChartView.swift: `.navigationBarTitleDisplayMode`
/// doesn't exist on macOS, and `.presentationDetents` has no effect on a
/// macOS sheet — an explicit `.frame` instead gives the window a sensible
/// fixed size.
struct DayHourlyForecastView: View {
    /// Dismisses this sheet, bound to the "Done" toolbar button.
    @Environment(\.dismiss) private var dismiss

    /// The day this sheet is showing an hourly breakdown for.
    let day: DailyForecastPeriod
    /// The full set of hourly periods to filter down to `day`'s date.
    let hours: [HourlyForecastPeriod]
    /// AQI figures used to annotate each hour card, when available.
    let aqiForecast: AQIForecast

    /// The sheet's navigation title: "Today"/"Tomorrow" or a weekday/date.
    private var dayLabel: String {
        let calendar = Calendar.current
        if calendar.isDateInToday(day.date) { return String(localized: "Today") }
        if calendar.isDateInTomorrow(day.date) { return String(localized: "Tomorrow") }
        return day.date.formatted(.dateTime.weekday(.wide).month().day())
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 72), spacing: 10)], spacing: 10) {
                    ForEach(hours) { hour in
                        HourForecastCard(period: hour, aqi: aqiForecast.nearestHourlyAQI(for: hour.time))
                    }
                }
                .padding()
            }
            .navigationTitle(dayLabel)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
        .frame(minWidth: 480, minHeight: 420)
    }
}

/// One card in a day's 24-Hour Forecast sheet — mirrors render_hour_card()
/// in current_weather.py.
struct HourForecastCard: View {
    /// The hourly forecast period this card displays.
    let period: HourlyForecastPeriod
    /// The AQI value nearest this hour, or nil if none is close enough / available.
    let aqi: Int?

    /// The user's currently-selected display units (Settings menu on
    /// DashboardView) — same `@AppStorage`-same-key pattern as TileView/
    /// HistoryChartView, so this card updates immediately if a preference
    /// changes while the forecast screen is already open.
    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed

    var body: some View {
        VStack(spacing: 5) {
            Text(period.time, format: .dateTime.hour().minute())
                .font(.caption2)
                .foregroundStyle(.secondary)
            Image(systemName: period.iconKey.systemImage)
                .foregroundStyle(Color.accentColor)
                .frame(height: 20)
            if let temperature = ForecastUnitConversion.convertTemperature(period.temperature, from: period.unit, to: temperatureUnit) {
                Text("\(temperature)\(temperatureUnit.symbol)")
                    .font(.subheadline.weight(.semibold))
            } else {
                Text("—")
                    .font(.subheadline)
            }
            if let pop = period.pop, pop > 0 {
                Text("\(pop)%")
                    .font(.caption2)
                    .foregroundStyle(Color.accentColor)
            }
            if let windSpeed = ForecastUnitConversion.convertWindText(period.windSpeed, to: speedUnit) {
                Text([period.windDirection.map(MeasurementInfo.localizedCompassPoint), windSpeed].compactMap { $0 }.joined(separator: " "))
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            if let windGust = ForecastUnitConversion.convertWindText(period.windGust, to: speedUnit) {
                Text("G \(windGust)", comment: "Hourly forecast card: wind gust, abbreviated")
                    .font(.caption2)
                    .foregroundStyle(.tertiary)
            }
            if let aqi {
                Text("AQI \(aqi)")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(AQIRisk.tier(forAQI: aqi).severity.badgeColor)
            }

            Spacer(minLength: 0)
        }
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, minHeight: TileMetrics.forecastHourCardHeight, alignment: .top)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(.separator, lineWidth: 1))
    }
}

/// One card in a 7-Day Forecast grid — mirrors render_day_card() in
/// current_weather.py.
struct DayForecastCard: View {
    /// The daily forecast period this card displays.
    let period: DailyForecastPeriod
    /// This date's max AQI value, or nil if unavailable.
    let aqi: Int?

    /// The user's currently-selected display units (Settings menu on
    /// DashboardView) — same `@AppStorage`-same-key pattern as HourForecastCard.
    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed

    /// The card's day label: "Today"/"Tomorrow" or an abbreviated weekday.
    private var dayLabel: String {
        let calendar = Calendar.current
        if calendar.isDateInToday(period.date) { return String(localized: "Today") }
        if calendar.isDateInTomorrow(period.date) { return String(localized: "Tomorrow") }
        return period.date.formatted(.dateTime.weekday(.abbreviated))
    }

    var body: some View {
        VStack(spacing: 6) {
            Text(dayLabel)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(.secondary)
            Image(systemName: period.iconKey.systemImage)
                .font(.title3)
                .foregroundStyle(Color.accentColor)
            HStack(spacing: 6) {
                // Unit symbol shown on "high" only (not "low" too) — one
                // scale for the pair reads clearly without repeating it,
                // the same convention apache/'s render_day_card() uses.
                if let high = ForecastUnitConversion.convertTemperature(period.high, from: period.unit, to: temperatureUnit) {
                    Text("\(high)\(temperatureUnit.symbol)").fontWeight(.semibold)
                } else {
                    Text("—")
                }
                if let low = ForecastUnitConversion.convertTemperature(period.low, from: period.unit, to: temperatureUnit) {
                    Text("\(low)°").foregroundStyle(.tertiary)
                }
            }
            .font(.subheadline)
            if let windSpeed = ForecastUnitConversion.convertWindText(period.windSpeed, to: speedUnit) {
                Text([period.windDirection.map(MeasurementInfo.localizedCompassPoint), windSpeed].compactMap { $0 }.joined(separator: " "))
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            if let windGust = ForecastUnitConversion.convertWindText(period.windGust, to: speedUnit) {
                Text("Gusts \(windGust)")
                    .font(.caption2)
                    .foregroundStyle(.tertiary)
            }
            if let aqi {
                SeverityBadge(text: String(localized: "AQI \(aqi)", comment: "Air Quality Index value"), severity: AQIRisk.tier(forAQI: aqi).severity)
            }
            Text(period.shortForecast)
                .font(.caption2)
                .foregroundStyle(.tertiary)
                .multilineTextAlignment(.center)
                .lineLimit(2)

            Spacer(minLength: 0)
        }
        .padding(12)
        .frame(maxWidth: .infinity, minHeight: TileMetrics.forecastDayCardHeight, alignment: .top)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(.separator, lineWidth: 1))
    }
}
