import SwiftUI

/// The "Forecast" tab of HomeView — a 7-day National Weather Service
/// forecast, with an AQI figure on each card where Open-Meteo's forecast
/// covers it. Mirrors render_forecast_section() in
/// apache/cgi-bin/current_weather.py, laid out as its own screen (a tab
/// alongside the dashboard) rather than a section below the tiles, mostly
/// for parity with the iOS app this was ported from — this window has
/// plenty of room for both, but splitting them keeps the two platforms'
/// navigation structure, and this file, identical. The title bar's
/// "at <device name>" subtitle mirrors DashboardView's own deviceName
/// subtitle — same `DeviceInfo.name`, fetched independently here since the
/// two tabs are siblings, not parent/child.
///
/// Unlike the web page (which shows a standing 24-Hour Forecast row above
/// the 7-Day Forecast, both always visible), this screen shows only the
/// 7-day grid — tap a day's card to see that day's own 24-hour breakdown in
/// a sheet. The hourly data behind that comes from the same fetch as
/// before, just widened to a full week (see `load()`) rather than a second
/// network round trip per tap. NWS's own hourly forecast horizon is
/// typically shorter than its 7-day outlook, so a day near the end of the
/// week may have no hourly data at all — tapping one of those raises an
/// alert instead of opening an empty sheet.
struct ForecastView: View {
    @Environment(CredentialsStore.self) private var credentialsStore

    @State private var hourly: [HourlyForecastPeriod] = []
    @State private var daily: [DailyForecastPeriod] = []
    @State private var aqiForecast = AQIForecast.empty
    @State private var isLoading = false
    @State private var errorMessage: String?
    @State private var selectedDay: DailyForecastPeriod?
    @State private var showingNoHourlyForecastAlert = false
    @State private var deviceName: String?

    private let nwsClient = NWSClient()
    private let airQualityClient = AirQualityClient()

    private var client: SenseCAPClient? {
        credentialsStore.credentials.map(SenseCAPClient.init)
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    if let errorMessage {
                        Label("Forecast unavailable: \(errorMessage)", systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(.red)
                            .font(.footnote)
                    } else if isLoading && daily.isEmpty {
                        ProgressView()
                            .frame(maxWidth: .infinity)
                            .padding(.top, 60)
                    } else {
                        dailySection
                    }
                }
                .padding()
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .navigationTitle("Forecast")
            .navigationSubtitle(deviceName.map { "at \($0)" } ?? "")
            .refreshable { await loadDetached() }
            .task { await loadDetached() }
            .sheet(item: $selectedDay) { day in
                DayHourlyForecastView(day: day, hours: hourlyPeriods(for: day), aqiForecast: aqiForecast)
            }
            .alert("No Forecast Available", isPresented: $showingNoHourlyForecastAlert) {
                Button("OK", role: .cancel) {}
            }
        }
    }

    private var dailySection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("7-Day Forecast")
                .font(.headline)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 112), spacing: 10)], spacing: 10) {
                ForEach(daily) { day in
                    Button {
                        selectDay(day)
                    } label: {
                        DayForecastCard(period: day, aqi: aqiForecast.dailyAQI(for: day.date))
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }

    /// Hours from the widened weekly fetch (see `load()`) that fall on the
    /// same calendar day as `day` — same same-day comparison every other
    /// per-day grouping in this app uses.
    private func hourlyPeriods(for day: DailyForecastPeriod) -> [HourlyForecastPeriod] {
        hourly.filter { Calendar.current.isDate($0.time, inSameDayAs: day.date) }
    }

    private func selectDay(_ day: DailyForecastPeriod) {
        if hourlyPeriods(for: day).isEmpty {
            showingNoHourlyForecastAlert = true
        } else {
            selectedDay = day
        }
    }

    /// `.task`/`.refreshable` await this instead of `load()` directly — see
    /// DashboardView's matching `refreshAllDetached()` doc comment: `load()`
    /// sets `isLoading = true` before its first `await`, and a state
    /// mutation inside a task SwiftUI itself owns can invalidate and cancel
    /// that very task on the resulting redraw. Wrapping in a plain,
    /// unstructured `Task` keeps the real work running to completion
    /// regardless.
    private func loadDetached() async {
        await Task { await load() }.value
    }

    private func load() async {
        guard let client else { return }
        isLoading = true
        defer { isLoading = false }
        do {
            let info = try await client.fetchDeviceInfo()
            // Set as soon as we have it, same as DashboardView's own
            // deviceName — a later NWS/AQI failure shouldn't blank out a
            // subtitle this screen already has.
            deviceName = info.name
            // Widened to a full week — NWS's own hourly horizon is usually
            // shorter than that, but asking for more than it has just
            // returns whatever's available (see NWSClient.fetchHourly's
            // .prefix(hours)) rather than erroring. This lets any of the
            // 7-Day Forecast's cards show its own hourly breakdown without
            // a second network round trip — see hourlyPeriods(for:).
            async let hourlyResult = nwsClient.fetchHourly(latitude: info.position.latitude, longitude: info.position.longitude, hours: 24 * 7)
            async let dailyResult = nwsClient.fetchDaily(latitude: info.position.latitude, longitude: info.position.longitude)
            let (fetchedHourly, fetchedDaily) = try await (hourlyResult, dailyResult)
            hourly = fetchedHourly
            daily = fetchedDaily
            errorMessage = nil

            // AQI has its own, separate failure mode (Open-Meteo down, or
            // its shorter ~4-5 day horizon not covering every period here)
            // — never let that take down the NWS forecast; just omit the
            // AQI figures that couldn't be resolved.
            aqiForecast = (try? await airQualityClient.fetchForecast(latitude: info.position.latitude, longitude: info.position.longitude)) ?? .empty
        } catch is CancellationError {
            // A newer refresh (e.g. pull-to-refresh racing the initial
            // .task load) superseded this one — not a real failure, so
            // leave whatever's already on screen alone rather than
            // clobbering it with a spurious "cancelled" error.
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }
}

/// The sheet opened by clicking a day in the 7-Day Forecast — that single
/// day's own 24-hour breakdown, reusing HourForecastCard's layout. Styled
/// like HistoryChartView's modal (NavigationStack, a "Done" button) for
/// consistency with this app's other tap-a-tile sheets. Two iOS-only pieces
/// don't carry over, same reasoning as HistoryChartView.swift:
/// `.navigationBarTitleDisplayMode` doesn't exist on macOS, and
/// `.presentationDetents` has no effect on a macOS sheet — an explicit
/// `.frame` instead gives the window a sensible fixed size.
private struct DayHourlyForecastView: View {
    @Environment(\.dismiss) private var dismiss

    let day: DailyForecastPeriod
    let hours: [HourlyForecastPeriod]
    let aqiForecast: AQIForecast

    private var dayLabel: String {
        let calendar = Calendar.current
        if calendar.isDateInToday(day.date) { return "Today" }
        if calendar.isDateInTomorrow(day.date) { return "Tomorrow" }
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
private struct HourForecastCard: View {
    let period: HourlyForecastPeriod
    let aqi: Int?

    var body: some View {
        VStack(spacing: 5) {
            Text(period.time, format: .dateTime.hour().minute())
                .font(.caption2)
                .foregroundStyle(.secondary)
            Image(systemName: period.iconKey.systemImage)
                .foregroundStyle(Color.accentColor)
                .frame(height: 20)
            if let temperature = period.temperature {
                Text("\(temperature)°\(period.unit)")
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

/// One card in the 7-Day Forecast grid — mirrors render_day_card() in
/// current_weather.py.
private struct DayForecastCard: View {
    let period: DailyForecastPeriod
    let aqi: Int?

    private var dayLabel: String {
        let calendar = Calendar.current
        if calendar.isDateInToday(period.date) { return "Today" }
        if calendar.isDateInTomorrow(period.date) { return "Tomorrow" }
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
                if let high = period.high {
                    Text("\(high)°").fontWeight(.semibold)
                } else {
                    Text("—")
                }
                if let low = period.low {
                    Text("\(low)°").foregroundStyle(.tertiary)
                }
            }
            .font(.subheadline)
            if let aqi {
                SeverityBadge(text: "AQI \(aqi)", severity: AQIRisk.tier(forAQI: aqi).severity)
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

#Preview {
    ForecastView()
        .environment(CredentialsStore())
}
