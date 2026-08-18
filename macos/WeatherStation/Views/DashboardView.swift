import Combine
import SwiftUI

/// Which tile's history chart is open in the sheet — a SenseCAP `Reading`
/// or the Air Quality tile (not a SenseCAP measurement, so it isn't a
/// `Reading`; see ChartSource in HistoryChartView.swift).
private enum SelectedTile: Identifiable {
    case reading(Reading)
    case airQuality(DevicePosition)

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
    @Environment(CredentialsStore.self) private var credentialsStore
    @AppStorage("appTheme") private var theme = AppTheme.system

    @State private var readings: [Reading] = []
    @State private var isLoading = false
    @State private var errorMessage: String?
    @State private var selectedTile: SelectedTile?
    @State private var showingResetConfirmation = false

    private let airQualityClient = AirQualityClient()
    @State private var airQualityReading: AirQualityReading?
    @State private var devicePosition: DevicePosition?
    @State private var deviceName: String?

    // SenseCAP only refreshes "latest telemetry" every ~5 minutes; matches
    // the cadence the Apache backend's own cache uses (see _cache.py).
    private let autoRefreshTimer = Timer.publish(every: 300, on: .main, in: .common).autoconnect()

    private let columns = [GridItem(.adaptive(minimum: 150), spacing: 12)]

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
