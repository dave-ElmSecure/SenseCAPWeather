import Combine
import SwiftUI

/// Which tile's history chart is open in the sheet — a SenseCAP `Reading`
/// or the Air Quality tile (not a SenseCAP measurement, so it isn't a
/// `Reading`; see ChartSource in HistoryChartView.swift).
private enum SelectedTile: Identifiable {
    /// A SenseCAP measurement tile was tapped.
    case reading(Reading)
    /// The Air Quality tile was tapped; carries the station position its
    /// history chart should query.
    case airQuality(DevicePosition)

    /// Stable identity for `.sheet(item:)` — the measurement_id for a
    /// reading, or the fixed "air_quality" key for the Air Quality tile.
    var id: String {
        switch self {
        case .reading(let reading): return reading.measurementID
        case .airQuality: return "air_quality"
        }
    }
}

/// The main screen — a grid of stat tiles for the latest reading, tap a
/// tile for its history chart. Mirrors current_weather.py, and
/// ios/WeatherStation/Views/DashboardView.swift almost exactly — the only
/// difference is the toolbar item placement (`.topBarTrailing` doesn't
/// exist on macOS; `.primaryAction` is the cross-platform equivalent that
/// lands it in the window toolbar's trailing area).
struct DashboardView: View {
    /// Supplies the credentials used to build a `SenseCAPClient`.
    @Environment(CredentialsStore.self) private var credentialsStore
    /// The user's chosen display theme, persisted under the "appTheme" key.
    @AppStorage("appTheme") private var theme = AppTheme.system
    /// The user's chosen display units for Temperature/Pressure/Wind Speed
    /// tiles and history charts — see UnitPreferences.swift.
    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.pressure) private var pressureUnit = UnitPreferenceKeys.defaultPressure
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed

    /// The latest SenseCAP readings, one per measurement.
    @State private var readings: [Reading] = []
    /// Whether a refresh is currently in flight.
    @State private var isLoading = false
    /// Message to show if the last SenseCAP refresh failed, or nil.
    @State private var errorMessage: String?
    /// Which tile's history chart sheet is open, or nil.
    @State private var selectedTile: SelectedTile?
    /// Whether to show the "reset credentials" confirmation dialog.
    @State private var showingResetConfirmation = false

    /// Fetches Open-Meteo air-quality data.
    private let airQualityClient = AirQualityClient()
    /// The current Air Quality tile's reading, or nil if unavailable.
    @State private var airQualityReading: AirQualityReading?
    /// The station's position, used both for the Air Quality tile's fetch
    /// and its history-chart source.
    @State private var devicePosition: DevicePosition?
    /// The station's display name, shown in the navigation subtitle.
    @State private var deviceName: String?

    // SenseCAP only refreshes "latest telemetry" every ~5 minutes; matches
    // the cadence the Apache backend's own cache uses (see _cache.py).
    /// Fires every 5 minutes to trigger a background refresh, matching how
    /// often SenseCAP's own "latest telemetry" data actually changes.
    private let autoRefreshTimer = Timer.publish(every: 300, on: .main, in: .common).autoconnect()

    /// Grid column layout for the tile grid: as many 150pt-minimum columns
    /// as fit, each spaced 12pt apart.
    private let columns = [GridItem(.adaptive(minimum: 150), spacing: 12)]

    /// A SenseCAP client built from the current credentials, or nil if none
    /// are set.
    private var client: SenseCAPClient? {
        credentialsStore.credentials.map { SenseCAPClient(credentials: $0) }
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if let latest = readings.map(\.time).max() {
                        Text("As of \(latest.formatted(date: .abbreviated, time: .standard))")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }

                    if let errorMessage {
                        Label(errorMessage, systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(.red)
                            .font(.footnote)
                    }

                    if readings.isEmpty && !isLoading && errorMessage == nil {
                        Text("No readings available yet.")
                            .foregroundStyle(.secondary)
                    }

                    LazyVGrid(columns: columns, spacing: 12) {
                        ForEach(readings) { reading in
                            Button {
                                selectedTile = .reading(reading)
                            } label: {
                                TileView(reading: reading)
                            }
                            .buttonStyle(.plain)
                        }

                        if let airQualityReading, let devicePosition {
                            Button {
                                selectedTile = .airQuality(devicePosition)
                            } label: {
                                AirQualityTileView(reading: airQualityReading)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
                .padding()
            }
            .navigationTitle("SenseCAP Weather")
            .navigationSubtitle(deviceName ?? "")
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    if isLoading {
                        ProgressView()
                            .controlSize(.small)
                    } else {
                        Menu {
                            Picker("Appearance", selection: $theme) {
                                ForEach(AppTheme.allCases) { theme in
                                    Label(theme.label, systemImage: theme.systemImage).tag(theme)
                                }
                            }
                            Picker("Temperature", selection: $temperatureUnit) {
                                ForEach(TemperatureUnit.allCases) { unit in
                                    Text(unit.label).tag(unit)
                                }
                            }
                            Picker("Pressure", selection: $pressureUnit) {
                                ForEach(PressureUnit.allCases) { unit in
                                    Text(unit.label).tag(unit)
                                }
                            }
                            Picker("Wind Speed", selection: $speedUnit) {
                                ForEach(SpeedUnit.allCases) { unit in
                                    Text(unit.label).tag(unit)
                                }
                            }
                            Button(role: .destructive) {
                                showingResetConfirmation = true
                            } label: {
                                Label("Change Device / Credentials", systemImage: "gearshape")
                            }
                        } label: {
                            Image(systemName: "ellipsis.circle")
                        }
                    }
                }
            }
            .refreshable { await refreshAllDetached() }
            .task { await refreshAllDetached() }
            .onReceive(autoRefreshTimer) { _ in
                Task { await refreshAll() }
            }
            .sheet(item: $selectedTile) { tile in
                switch tile {
                case .reading(let reading):
                    HistoryChartView(source: .sensecap(measurementID: reading.measurementID), label: reading.label)
                        .environment(credentialsStore)
                case .airQuality(let position):
                    HistoryChartView(source: .airQuality(position), label: "Air Quality")
                        .environment(credentialsStore)
                }
            }
            .confirmationDialog(
                "This clears your saved device EUI and API credentials. You'll be asked for them again.",
                isPresented: $showingResetConfirmation,
                titleVisibility: .visible
            ) {
                Button("Reset", role: .destructive) { credentialsStore.clear() }
                Button("Cancel", role: .cancel) {}
            }
        }
    }

    /// `.task`/`.refreshable` both await this indirectly via `refreshAllDetached()`
    /// below rather than calling this directly — see its doc comment for why.
    private func refreshAll() async {
        async let weather: () = refreshReadings()
        async let air: () = refreshAirQuality()
        _ = await (weather, air)
    }

    /// `refreshReadings()` sets `isLoading = true` before its first `await`,
    /// which changes this view's toolbar (spinner vs. menu) mid-refresh. If
    /// that state mutation happens *inside* a task SwiftUI itself owns —
    /// `.task`/`.refreshable`'s own tasks are tied to the view's redraw
    /// cycle — the resulting redraw can invalidate and cancel that very
    /// task before the fetch finishes: pull-to-refresh would show its
    /// spinner, then quietly do nothing (the underlying URLSession call
    /// having been cancelled), since neither `.task` nor `.refreshable`
    /// is meant to be cancelled by the *own* work it's running. Wrapping
    /// the real work in a plain, unstructured `Task` sidesteps this: that
    /// inner task isn't tied to the view's redraw-driven task lifecycle
    /// the way `.task`/`.refreshable`'s own tasks are, so it keeps running
    /// to completion regardless of how many times the body redraws while
    /// it's in flight. (This is a documented SwiftUI behavior, not a bug
    /// in this app's code — see e.g.
    /// https://antongubarenko.substack.com/p/swiftui-refreshable-task-cancellation.)
    private func refreshAllDetached() async {
        await Task { await refreshAll() }.value
    }

    /// Fetches the latest SenseCAP readings, updating `readings` on success
    /// or `errorMessage` on failure.
    private func refreshReadings() async {
        guard let client else { return }
        isLoading = true
        defer { isLoading = false }
        do {
            readings = try await client.fetchLatestReadings()
            errorMessage = nil
        } catch is CancellationError {
            // A newer refresh (e.g. pull-to-refresh racing the initial
            // .task load) superseded this one — not a real failure, so
            // leave whatever's already on screen alone rather than
            // clobbering it with a spurious "cancelled" error.
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }

    /// Never surfaces an error to the UI — mirrors render_air_quality_tile()
    /// on the web (returns "" — no tile at all — on any failure, including
    /// no position on file for this device with SenseCAP). A single missing
    /// tile is low-friction enough not to need its own error banner on top
    /// of the SenseCAP one.
    private func refreshAirQuality() async {
        guard let client else { return }
        do {
            let info = try await client.fetchDeviceInfo()
            // Set as soon as we have it, before the Open-Meteo call below —
            // a transient Air Quality failure shouldn't blank out a device
            // name the title bar already has.
            deviceName = info.name
            let reading = try await airQualityClient.fetchCurrent(
                latitude: info.position.latitude, longitude: info.position.longitude
            )
            devicePosition = info.position
            airQualityReading = reading
        } catch is CancellationError {
            // Superseded by a newer refresh — leave the tile as it is.
        } catch {
            airQualityReading = nil
            devicePosition = nil
        }
    }
}

#Preview {
    DashboardView()
        .environment(CredentialsStore())
}
