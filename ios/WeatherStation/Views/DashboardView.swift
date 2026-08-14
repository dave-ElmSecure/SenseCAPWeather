import Combine
import SwiftUI

/// The main screen — a grid of stat tiles for the latest reading, tap a
/// tile for its history chart. Mirrors current_weather.py.
struct DashboardView: View {
    @Environment(CredentialsStore.self) private var credentialsStore

    @State private var readings: [Reading] = []
    @State private var isLoading = false
    @State private var errorMessage: String?
    @State private var selectedReading: Reading?
    @State private var showingResetConfirmation = false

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
                                selectedReading = reading
                            } label: {
                                TileView(reading: reading)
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
            .refreshable { await refresh() }
            .task { await refresh() }
            .onReceive(autoRefreshTimer) { _ in
                Task { await refresh() }
            }
            .sheet(item: $selectedReading) { reading in
                HistoryChartView(measurementID: reading.measurementID, label: reading.label)
                    .environment(credentialsStore)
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

    private func refresh() async {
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
}

#Preview {
    DashboardView()
        .environment(CredentialsStore())
}
