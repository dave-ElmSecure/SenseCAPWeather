import Combine
import CoreLocation
import SwiftUI

/// Which tile's history chart is open in the sheet — a SenseCAP `Reading`
/// or the Air Quality tile (not a SenseCAP measurement, so it isn't a
/// `Reading`; see ChartSource in HistoryChartView.swift).
private enum SelectedTile: Identifiable {
    case reading(Reading)
    case airQuality(latitude: Double, longitude: Double)

    var id: String {
        switch self {
        case .reading(let reading): return reading.measurementID
        case .airQuality: return "air_quality"
        }
    }
}

/// The main screen — a grid of stat tiles for the latest reading, tap a
/// tile for its history chart. Mirrors current_weather.py.
struct DashboardView: View {
    @Environment(CredentialsStore.self) private var credentialsStore

    @State private var readings: [Reading] = []
    @State private var isLoading = false
    @State private var errorMessage: String?
    @State private var selectedTile: SelectedTile?
    @State private var showingResetConfirmation = false

    @State private var locationProvider = LocationProvider()
    private let airQualityClient = AirQualityClient()
    @State private var airQualityReading: AirQualityReading?
    @State private var airQualityCoordinate: CLLocationCoordinate2D?

    // SenseCAP only refreshes "latest telemetry" every ~5 minutes; matches
    // the cadence the Apache backend's own cache uses (see _cache.py).
    private let autoRefreshTimer = Timer.publish(every: 300, on: .main, in: .common).autoconnect()

    private let columns = [GridItem(.adaptive(minimum: 150), spacing: 12)]

    private var client: SenseCAPClient? {
        credentialsStore.credentials.map(SenseCAPClient.init)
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

                        if let airQualityReading, let coordinate = airQualityCoordinate {
                            Button {
                                selectedTile = .airQuality(latitude: coordinate.latitude, longitude: coordinate.longitude)
                            } label: {
                                AirQualityTileView(reading: airQualityReading)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
                .padding()
            }
            .navigationTitle("Current Weather")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    if isLoading {
                        ProgressView()
                    } else {
                        Menu {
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
            .refreshable { await refreshAll() }
            .task { await refreshAll() }
            .onReceive(autoRefreshTimer) { _ in
                Task { await refreshAll() }
            }
            .sheet(item: $selectedTile) { tile in
                switch tile {
                case .reading(let reading):
                    HistoryChartView(source: .sensecap(measurementID: reading.measurementID), label: reading.label)
                        .environment(credentialsStore)
                case .airQuality(let latitude, let longitude):
                    HistoryChartView(source: .airQuality(latitude: latitude, longitude: longitude), label: "Air Quality")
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

    private func refreshAll() async {
        async let weather: () = refreshReadings()
        async let air: () = refreshAirQuality()
        _ = await (weather, air)
    }

    private func refreshReadings() async {
        guard let client else { return }
        isLoading = true
        defer { isLoading = false }
        do {
            readings = try await client.fetchLatestReadings()
            errorMessage = nil
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }

    /// Never surfaces an error to the UI — mirrors render_air_quality_tile()
    /// on the web (returns "" — no tile at all — on any failure, including
    /// denied location permission). A single missing tile is low-friction
    /// enough not to need its own error banner on top of the SenseCAP one.
    private func refreshAirQuality() async {
        do {
            let coordinate = try await locationProvider.currentCoordinate()
            let reading = try await airQualityClient.fetchCurrent(latitude: coordinate.latitude, longitude: coordinate.longitude)
            airQualityCoordinate = coordinate
            airQualityReading = reading
        } catch {
            airQualityReading = nil
            airQualityCoordinate = nil
        }
    }
}

#Preview {
    DashboardView()
        .environment(CredentialsStore())
}
