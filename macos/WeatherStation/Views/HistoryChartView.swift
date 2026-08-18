import Charts
import SwiftUI

/// Where a HistoryChartView's data comes from — mirrors the web dashboard's
/// `data-chart-source` tile attribute (see current_weather.py): SenseCAP
/// tiles chart a `measurement_id` via weather_history.py equivalent
/// (SenseCAPClient.fetchHistory); the Air Quality tile isn't a SenseCAP
/// measurement, so it charts via AirQualityClient instead, using the
/// station's position (DevicePosition) rather than a measurement ID.
enum ChartSource {
    case sensecap(measurementID: String)
    case airQuality(DevicePosition)
}

/// Tap-a-tile history chart — mirrors the modal on current_weather.py and
/// ios/WeatherStation/Views/HistoryChartView.swift's sheet almost exactly:
/// a 24h/7d/30d range picker and a smoothed line+area chart with a
/// crosshair/tooltip via native Swift Charts (chartXSelection). Two iOS-only
/// pieces don't carry over: `.navigationBarTitleDisplayMode` doesn't exist
/// on macOS (there's no large-vs-inline title distinction in a sheet's
/// title bar here), and `.presentationDetents` has no visual effect on a
/// macOS sheet (those are fixed-size modal windows, not a resizable sheet
/// that can snap to fractions of the screen) — an explicit `.frame` instead
/// gives the window a sensible fixed size.
struct HistoryChartView: View {
    @Environment(CredentialsStore.self) private var credentialsStore
    @Environment(\.dismiss) private var dismiss

    let source: ChartSource
    let label: String

    @State private var range: HistoryRange = .day
    @State private var points: [HistoryPoint] = []
    @State private var unit: String = ""
    @State private var isLoading = false
    @State private var errorMessage: String?
    @State private var selectedDate: Date?

    private var client: SenseCAPClient? {
        credentialsStore.credentials.map { SenseCAPClient(credentials: $0) }
    }

    private let airQualityClient = AirQualityClient()

    var body: some View {
        NavigationStack {
            VStack(spacing: 16) {
                Picker("Range", selection: $range) {
                    ForEach(HistoryRange.allCases) { range in
                        Text(range.label).tag(range)
                    }
                }
                .pickerStyle(.segmented)
                .padding(.horizontal)

                Group {
                    if isLoading && points.isEmpty {
                        ProgressView()
                    } else if let errorMessage {
                        Label(errorMessage, systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(.red)
                            .font(.footnote)
                            .padding(.horizontal)
                    } else if points.isEmpty {
                        Text("No data available for this range.")
                            .foregroundStyle(.secondary)
                    } else {
                        chart
                            .padding(.horizontal)
                            .opacity(isLoading ? 0.4 : 1)
                    }
                }
                .frame(maxHeight: .infinity)
            }
            .padding(.top)
            .navigationTitle(label)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
            .task(id: range) { await load() }
        }
        .frame(minWidth: 480, minHeight: 420)
    }

    private var chart: some View {
        Chart(points) { point in
            AreaMark(x: .value("Time", point.date), y: .value("Value", point.value))
                .interpolationMethod(.catmullRom)
                .foregroundStyle(Color.accentColor.opacity(0.12))

            LineMark(x: .value("Time", point.date), y: .value("Value", point.value))
                .interpolationMethod(.catmullRom)
                .foregroundStyle(Color.accentColor)
                .lineStyle(StrokeStyle(lineWidth: 2, lineCap: .round, lineJoin: .round))
        }
        .chartXAxis {
            AxisMarks(values: .automatic(desiredCount: 5)) { _ in
                AxisGridLine()
                AxisValueLabel(format: xAxisFormat)
            }
        }
        .chartYAxis {
            AxisMarks(position: .leading)
        }
        .chartXSelection(value: $selectedDate)
        .chartOverlay { proxy in
            if let selectedDate, let nearest = nearestPoint(to: selectedDate) {
                GeometryReader { geometry in
                    if let plotFrame = proxy.plotFrame,
                       let x = proxy.position(forX: nearest.date) {
                        let frame = geometry[plotFrame]
                        tooltip(for: nearest)
                            .position(x: min(max(x + frame.minX, 60), frame.maxX - 60), y: frame.minY + 24)
                    }
                }
            }
        }
        .frame(minHeight: 260)
    }

    private func tooltip(for point: HistoryPoint) -> some View {
        VStack(spacing: 2) {
            Text(point.date.formatted(date: .abbreviated, time: .shortened))
                .font(.caption2)
                .foregroundStyle(.secondary)
            Text("\(ReadingFormatter.formatValue(point.value)) \(unit)")
                .font(.caption.weight(.semibold))
        }
        .padding(8)
        .background(.background, in: RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(.separator))
        .fixedSize()
    }

    private func nearestPoint(to date: Date) -> HistoryPoint? {
        points.min(by: { abs($0.date.timeIntervalSince(date)) < abs($1.date.timeIntervalSince(date)) })
    }

    private var xAxisFormat: Date.FormatStyle {
        switch range {
        case .day: return .dateTime.hour().minute()
        case .week: return .dateTime.weekday(.abbreviated).month(.abbreviated).day()
        case .month: return .dateTime.month(.abbreviated).day()
        }
    }

    private func load() async {
        isLoading = true
        defer { isLoading = false }
        do {
            switch source {
            case .sensecap(let measurementID):
                guard let client else { return }
                points = try await client.fetchHistory(measurementID: measurementID, range: range)
                let fallback = MeasurementInfo.info(for: measurementID).unit
                unit = ReadingFormatter.chartValue(measurementID: measurementID, rawValue: 0, fallbackUnit: fallback).unit
            case .airQuality(let position):
                points = try await airQualityClient.fetchHistory(latitude: position.latitude, longitude: position.longitude, range: range)
                unit = "AQI"
            }
            errorMessage = nil
        } catch is CancellationError {
            // .task(id: range) cancels the in-flight load whenever the user
            // switches ranges — not a real failure, the new range's load
            // is already on its way in behind this one.
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }
}

#Preview {
    HistoryChartView(source: .sensecap(measurementID: "4097"), label: "Air Temperature")
        .environment(CredentialsStore())
}
