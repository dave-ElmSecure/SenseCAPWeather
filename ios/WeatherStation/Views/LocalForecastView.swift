import SwiftUI

/// Third page of HomeView's swipeable pager — the same 7-day National
/// Weather Service forecast as ForecastView, but sourced from the phone's
/// own current location (via LocationProvider/CoreLocation) instead of the
/// SenseCAP station's registered position. Reuses ForecastView's card
/// views (ForecastCards.swift) and tap-a-day-for-its-24-hours sheet
/// behavior exactly — the only real difference is where the coordinate
/// comes from, and the error states around getting one (permission denied,
/// location unavailable) instead of a SenseCAP fetch failing.
///
/// This app has no SenseCAP equivalent of "the phone's own position" (see
/// ios/README.md's Air Quality tile note on why the dashboard deliberately
/// uses the station's SenseCAP position instead of CoreLocation) — this
/// screen is the one place in the app that does ask CoreLocation for it,
/// scoped narrowly to this one page rather than reintroducing it dashboard-wide.
struct LocalForecastView: View {
    /// Supplies the device's current one-shot location.
    @State private var locationProvider = LocationProvider()

    /// Hourly forecast periods for the current location, widened to a full
    /// week so any day's sheet can show its own hourly breakdown.
    @State private var hourly: [HourlyForecastPeriod] = []
    /// Daily forecast periods for the current location.
    @State private var daily: [DailyForecastPeriod] = []
    /// AQI figures for the current location, or `.empty` if unavailable.
    @State private var aqiForecast = AQIForecast.empty
    /// Whether a load is currently in flight.
    @State private var isLoading = false
    /// Message to show if the last load failed, or nil.
    @State private var errorMessage: String?
    /// The day currently selected for its hourly-breakdown sheet, or nil.
    @State private var selectedDay: DailyForecastPeriod?
    /// Whether to show the "no hourly data for this day" alert.
    @State private var showingNoHourlyForecastAlert = false

    /// Fetches the NWS (or Open-Meteo fallback) forecast.
    private let forecastService = ForecastService()
    /// Fetches Open-Meteo air-quality data.
    private let airQualityClient = AirQualityClient()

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
            .navigationTitle("Local Forecast")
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

    /// The 7-Day Forecast grid section, tapping a card to open its hourly sheet.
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
    /// same calendar day as `day` — same same-day comparison ForecastView
    /// uses.
    ///
    /// - Parameter day: The daily period to find matching hourly periods for.
    /// - Returns: The hourly periods that fall on `day`'s calendar date.
    private func hourlyPeriods(for day: DailyForecastPeriod) -> [HourlyForecastPeriod] {
        hourly.filter { Calendar.current.isDate($0.time, inSameDayAs: day.date) }
    }

    /// Handles tapping a day card: opens its hourly sheet, or shows an
    /// alert if no hourly data is available for it.
    ///
    /// - Parameter day: The tapped daily forecast period.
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

    /// Requests the device's current location, then fetches the hourly/
    /// daily forecast and (best-effort) AQI forecast for it, updating
    /// state on success or `errorMessage` on failure.
    private func load() async {
        isLoading = true
        defer { isLoading = false }
        do {
            let coordinate = try await locationProvider.currentCoordinate()
            // Widened to a full week, same reasoning as ForecastView's
            // load() — lets any of the 7-Day Forecast's cards show its own
            // hourly breakdown without a second location fix or network
            // round trip.
            async let hourlyResult = forecastService.fetchHourly(latitude: coordinate.latitude, longitude: coordinate.longitude, hours: 24 * 7)
            async let dailyResult = forecastService.fetchDaily(latitude: coordinate.latitude, longitude: coordinate.longitude)
            let (fetchedHourly, fetchedDaily) = try await (hourlyResult, dailyResult)
            hourly = fetchedHourly
            daily = fetchedDaily
            errorMessage = nil

            // AQI has its own, separate failure mode (Open-Meteo down, or
            // its shorter ~4-5 day horizon not covering every period here)
            // — never let that take down the NWS forecast; just omit the
            // AQI figures that couldn't be resolved.
            aqiForecast = (try? await airQualityClient.fetchForecast(latitude: coordinate.latitude, longitude: coordinate.longitude)) ?? .empty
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

#Preview {
    LocalForecastView()
}
