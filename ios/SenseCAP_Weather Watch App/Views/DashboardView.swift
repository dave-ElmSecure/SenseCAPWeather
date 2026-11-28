import SwiftUI

/// The watch app's only screen — a single scrollable column of the same
/// readings as ios/'s DashboardView tile grid, plus the Air Quality row.
/// No history charts (tap-for-chart doesn't fit a watch screen well) and no
/// forecast screen (see README.md) — this is deliberately just
/// "what does the station say right now."
struct DashboardView: View {
    /// Supplies the credentials used to build a `SenseCAPClient`.
    @Environment(CredentialsStore.self) private var credentialsStore

    /// The latest SenseCAP readings, one per measurement.
    @State private var readings: [Reading] = []
    /// Each measurement's last-24-hours low/high, keyed by measurement_id
    /// (raw units) — fetched alongside `readings`; a failed fetch keeps the
    /// previous values rather than blanking them.
    @State private var dailyExtremes: [String: ValueRange] = [:]
    /// The Air Quality row's 24-hour AQI low/high, or nil if unavailable.
    @State private var airQualityExtremes: ValueRange?
    /// Whether a refresh is currently in flight.
    @State private var isLoading = false
    /// Message to show if the last SenseCAP refresh failed, or nil.
    @State private var errorMessage: String?

    /// Fetches Open-Meteo air-quality data.
    private let airQualityClient = AirQualityClient()
    /// The current Air Quality row's reading, or nil if unavailable.
    @State private var airQualityReading: AirQualityReading?
    /// The station's display name, shown above the readings list.
    @State private var deviceName: String?

    // Same cadence as ios/'s DashboardView — SenseCAP only refreshes
    // "latest telemetry" every ~5 minutes, so refreshing more often than
    // that would just repeat the same reading.
    /// Fires every 5 minutes to trigger a background refresh, matching how
    /// often SenseCAP's own "latest telemetry" data actually changes.
    private let autoRefreshTimer = Timer.publish(every: 300, on: .main, in: .common).autoconnect()

    /// A SenseCAP client built from the current credentials, or nil if none
    /// are set.
    private var client: SenseCAPClient? {
        credentialsStore.credentials.map { SenseCAPClient(credentials: $0) }
    }

    var body: some View {
        NavigationStack {
            List {
                if let deviceName {
                    Text(deviceName)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                if let latest = readings.map(\.time).max() {
                    Text(latest, format: .dateTime.hour().minute())
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                }

                if let errorMessage {
                    Label(errorMessage, systemImage: "exclamationmark.triangle.fill")
                        .foregroundStyle(.red)
                        .font(.caption2)
                }

                if readings.isEmpty && !isLoading && errorMessage == nil {
                    Text("No readings available yet.")
                        .foregroundStyle(.secondary)
                }

                ForEach(readings) { reading in
                    ReadingRowView(reading: reading, extremes: dailyExtremes[reading.measurementID])
                }

                if let airQualityReading {
                    AirQualityRowView(reading: airQualityReading, extremes: airQualityExtremes)
                }
            }
            .navigationTitle("Weather")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    if isLoading {
                        ProgressView()
                    }
                }
            }
            .refreshable { await refreshAllDetached() }
            .task { await refreshAllDetached() }
            .onReceive(autoRefreshTimer) { _ in
                Task { await refreshAll() }
            }
        }
    }

    /// `.task`/`.refreshable` both await this indirectly via
    /// `refreshAllDetached()` below rather than calling this directly — see
    /// its doc comment for why (mirrors ios/'s DashboardView exactly).
    private func refreshAll() async {
        async let weather: () = refreshReadings()
        async let extremes: () = refreshDailyExtremes()
        async let air: () = refreshAirQuality()
        _ = await (weather, extremes, air)
    }

    /// See ios/'s DashboardView.refreshAllDetached() doc comment — the same
    /// SwiftUI `.task`/`.refreshable` cancellation pitfall applies here.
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
            // A newer refresh superseded this one — leave the screen as is.
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }

    /// Fetches every measurement's 24-hour low/high for the rows. Never
    /// surfaces an error: the low/high line is supplementary, so on failure
    /// the rows keep whatever they last showed (or simply have no line).
    private func refreshDailyExtremes() async {
        guard let client else { return }
        do {
            dailyExtremes = try await client.fetchDailyExtremes()
        } catch {
            // Cancelled or failed — leave the previous values in place.
        }
    }

    /// Never surfaces an error to the UI — mirrors ios/'s
    /// refreshAirQuality() (in turn mirroring render_air_quality_tile() on
    /// the web): no position on file, or an Open-Meteo failure, both just
    /// mean the row doesn't render.
    private func refreshAirQuality() async {
        guard let client else { return }
        do {
            let info = try await client.fetchDeviceInfo()
            deviceName = info.name
            let reading = try await airQualityClient.fetchCurrent(
                latitude: info.position.latitude, longitude: info.position.longitude
            )
            airQualityReading = reading
            // Best-effort: a failure here only drops the row's low/high line.
            airQualityExtremes = try? await airQualityClient.fetchLast24hAQIRange(
                latitude: info.position.latitude, longitude: info.position.longitude
            )
        } catch is CancellationError {
            // Superseded by a newer refresh — leave the row as it is.
        } catch {
            airQualityReading = nil
            airQualityExtremes = nil
        }
    }
}

#Preview {
    DashboardView()
        .environment(CredentialsStore())
}
