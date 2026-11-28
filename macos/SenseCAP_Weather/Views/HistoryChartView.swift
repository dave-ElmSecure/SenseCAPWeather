import Charts
import SwiftUI

/// Where a HistoryChartView's data comes from — mirrors the web dashboard's
/// `data-chart-source` tile attribute (see current_weather.py): SenseCAP
/// tiles chart a `measurement_id` via weather_history.py equivalent
/// (SenseCAPClient.fetchHistory); the Air Quality tile isn't a SenseCAP
/// measurement, so it charts via AirQualityClient instead, using the
/// station's position (DevicePosition) rather than a measurement ID.
enum ChartSource {
    /// A SenseCAP measurement's history, fetched by measurement_id.
    case sensecap(measurementID: String)
    /// The Air Quality tile's history, fetched by station position.
    case airQuality(DevicePosition)
}

/// Tap-a-tile history chart — mirrors the modal on current_weather.py and
/// ios/SenseCAP_Weather/Views/HistoryChartView.swift's sheet almost exactly:
/// a 24h/7d/30d range picker, the plotted range's min/max, and a smoothed line+area chart with a
/// crosshair/tooltip via native Swift Charts (chartXSelection). Two iOS-only
/// pieces don't carry over: `.navigationBarTitleDisplayMode` doesn't exist
/// on macOS (there's no large-vs-inline title distinction in a sheet's
/// title bar here), and `.presentationDetents` has no visual effect on a
/// macOS sheet (those are fixed-size modal windows, not a resizable sheet
/// that can snap to fractions of the screen) — an explicit `.frame` instead
/// gives the window a sensible fixed size.
///
/// One measurement isn't plotted as the values SenseCAP reports: Rain
/// Accumulation ("4213") is a since-station-reset running counter, so each
/// of its points is instead the rain that fell in the 24 hours ending at
/// that point — the same figure its tile shows, asked at each point's own
/// moment. See `load()`.
struct HistoryChartView: View {
    /// Supplies the credentials used to build a `SenseCAPClient` for the
    /// `.sensecap` chart source.
    @Environment(CredentialsStore.self) private var credentialsStore
    /// Dismisses this sheet, bound to the "Done" toolbar button.
    @Environment(\.dismiss) private var dismiss

    /// Which data source (and, for SenseCAP, which measurement) to chart.
    let source: ChartSource
    /// The chart's navigation title (the tile's label).
    let label: String

    /// The currently-selected preset lookback window.
    @State private var range: HistoryRange = .day
    /// The loaded chart points for `range`, in SenseCAP's own raw unit —
    /// see `convertedPoints` for the values this view actually plots.
    @State private var points: [HistoryPoint] = []
    /// The user's currently-selected display units (Settings menu on
    /// DashboardView) — same `@AppStorage`-same-key pattern as TileView, so
    /// this chart updates immediately if a preference changes while it's
    /// already open, with no re-fetch.
    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.pressure) private var pressureUnit = UnitPreferenceKeys.defaultPressure
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed
    /// Whether a load is currently in flight.
    @State private var isLoading = false
    /// Message to show if the last load failed, or nil.
    @State private var errorMessage: String?
    /// The date currently under the crosshair/tooltip, or nil.
    @State private var selectedDate: Date?

    /// A SenseCAP client built from the current credentials, or nil if none
    /// are set; used only for the `.sensecap` chart source.
    private var client: SenseCAPClient? {
        credentialsStore.credentials.map { SenseCAPClient(credentials: $0) }
    }

    /// Fetches Open-Meteo air-quality history; used only for the
    /// `.airQuality` chart source.
    private let airQualityClient = AirQualityClient()

    /// The currently-selected display units, bundled for `ReadingFormatter`.
    private var preferences: UnitPreferences {
        UnitPreferences(temperature: temperatureUnit, pressure: pressureUnit, speed: speedUnit)
    }

    /// `points` converted to the currently-selected display unit — what
    /// this view actually plots/measures everywhere below. `.airQuality`
    /// points have no SenseCAP measurement_id to convert by, so they pass
    /// through unchanged (AQI has no alternate unit).
    private var convertedPoints: [HistoryPoint] {
        guard case .sensecap(let measurementID) = source else { return points }
        return points.map { point in
            let converted = ReadingFormatter.chartValue(measurementID: measurementID, rawValue: point.value, fallbackUnit: "", preferences: preferences).value
            return HistoryPoint(date: point.date, value: converted)
        }
    }

    /// The display unit shown in the tooltip and (implicitly, via
    /// `convertedPoints`) the y-axis — computed from `source`/`preferences`
    /// rather than stored, so it too stays live if a preference changes.
    private var unit: String {
        switch source {
        case .sensecap(let measurementID):
            let fallback = MeasurementInfo.info(for: measurementID).unit
            return ReadingFormatter.chartValue(measurementID: measurementID, rawValue: 0, fallbackUnit: fallback, preferences: preferences).unit
        case .airQuality:
            return "AQI"
        }
    }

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
                        VStack(spacing: 12) {
                            if let extremes {
                                extremesRow(extremes)
                                    .padding(.horizontal)
                            }
                            chart
                                .padding(.horizontal)
                        }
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

    /// Measurement IDs whose y-axis reserves 10% of the plotted range as
    /// headroom above and below the data, rather than the tight-to-data fit
    /// Swift Charts uses by default — scoped to Temperature and Barometric
    /// Pressure, since their readings tend to hover in a narrow band where a
    /// tight fit reads as more volatile than it is. Mirrors the 10% padding
    /// current_weather.py's renderChart() applies to every chart, but kept
    /// narrower here as a deliberate per-measurement choice rather than a
    /// blanket default.
    private static let paddedYAxisMeasurementIDs: Set<String> = ["4097", "4101"]

    /// True when this chart is showing SenseCAP's Rain Accumulation
    /// measurement, whose points are trailing 24-hour totals rather than the
    /// raw readings SenseCAP reports — see `load()`.
    private var isRainAccumulation: Bool {
        guard case .sensecap(let measurementID) = source else { return false }
        return measurementID == RainAccumulation.measurementID
    }

    /// This chart's y-axis domain: zero to 10% above the highest plotted
    /// value for Rain Accumulation, the data range padded 10% above and
    /// below for `paddedYAxisMeasurementIDs`, or nil to let Swift Charts
    /// pick its own automatic domain for everything else.
    private var paddedYDomain: ClosedRange<Double>? {
        // Rainfall is a quantity, not a level: "no rain" is a meaningful
        // zero and the filled area under the line should be read against it,
        // so this axis is anchored at 0 rather than fitted to the data's own
        // (possibly all-zero) range.
        if isRainAccumulation {
            let upperBound = convertedPoints.map(\.value).max() ?? 0
            return 0...(upperBound > 0 ? upperBound * 1.1 : 1)
        }
        guard case .sensecap(let measurementID) = source,
              Self.paddedYAxisMeasurementIDs.contains(measurementID),
              var lowerBound = convertedPoints.map(\.value).min(),
              var upperBound = convertedPoints.map(\.value).max() else {
            return nil
        }
        if lowerBound == upperBound { lowerBound -= 1; upperBound += 1 } // a perfectly flat reading still needs headroom
        let pad = (upperBound - lowerBound) * 0.1
        return (lowerBound - pad)...(upperBound + pad)
    }

    /// The smoothed line+area chart, with a tap-to-inspect crosshair/tooltip.
    @ViewBuilder
    private var chart: some View {
        if let paddedYDomain {
            chartMarks.chartYScale(domain: paddedYDomain)
        } else {
            chartMarks
        }
    }

    /// The chart's marks and axes, shared by both `chart` branches above so
    /// the conditional `.chartYScale(domain:)` can be applied only when
    /// `paddedYDomain` is non-nil without duplicating every other modifier.
    private var chartMarks: some View {
        Chart(convertedPoints) { point in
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

    /// The lowest and highest values currently plotted, in the selected
    /// display unit — i.e. the min/max of exactly what the chart is showing
    /// for the selected range (so for Rain Accumulation, the min/max of the
    /// trailing 24-hour totals, not of SenseCAP's raw since-reset counter).
    ///
    /// - Returns: `(min, max)` from `convertedPoints`, or nil when there are
    ///   no points to measure. `min <= max` always; they're equal for a
    ///   single point or a perfectly flat series.
    private var extremes: (min: Double, max: Double)? {
        let values = convertedPoints.map(\.value)
        guard let low = values.min(), let high = values.max() else { return nil }
        return (low, high)
    }

    /// Formats one min/max figure with its unit — the same formatting the
    /// tooltip uses, except that the two rain measurements ("4113",
    /// "4213") always get exactly one decimal place, matching how their
    /// dashboard tiles show them (see ReadingFormatter.displayString).
    ///
    /// - Parameter value: A value already in the display unit (from
    ///   `convertedPoints`); any finite Double.
    /// - Returns: e.g. "12.3 °F", "0.0 mm", or "42 AQI".
    private func formatExtreme(_ value: Double) -> String {
        let number: String
        if case .sensecap(let measurementID) = source, measurementID == "4113" || measurementID == RainAccumulation.measurementID {
            number = String(format: "%.1f", value)
        } else {
            number = ReadingFormatter.formatValue(value)
        }
        return unit.isEmpty ? number : "\(number) \(unit)"
    }

    /// The "Min … / Max …" summary shown above the chart for the selected
    /// range.
    ///
    /// - Parameter extremes: The `(min, max)` pair from `extremes`.
    /// - Returns: A single row with the minimum on the left and the maximum
    ///   on the right.
    private func extremesRow(_ extremes: (min: Double, max: Double)) -> some View {
        HStack {
            extremeLabel(title: "Min", value: extremes.min, systemImage: "arrow.down")
            Spacer()
            extremeLabel(title: "Max", value: extremes.max, systemImage: "arrow.up")
        }
    }

    /// One half of `extremesRow` — a caption-sized title over the
    /// formatted value.
    ///
    /// - Parameters:
    ///   - title: "Min" or "Max".
    ///   - value: The figure to show, in the display unit.
    ///   - systemImage: SF Symbol shown beside `title`.
    /// - Returns: A small two-line label.
    private func extremeLabel(title: String, value: Double, systemImage: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Label(title, systemImage: systemImage)
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(formatExtreme(value))
                .font(.headline)
                .monospacedDigit()
        }
    }

    /// The floating tooltip shown for the point nearest the current crosshair position.
    ///
    /// - Parameter point: The history point to describe.
    /// - Returns: A small card showing `point`'s time and formatted value.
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

    /// Finds the plotted point closest in time to `date`, for crosshair snapping.
    ///
    /// - Parameter date: The target date (from `chartXSelection`).
    /// - Returns: The nearest `HistoryPoint`, or nil if `points` is empty.
    private func nearestPoint(to date: Date) -> HistoryPoint? {
        convertedPoints.min(by: { abs($0.date.timeIntervalSince(date)) < abs($1.date.timeIntervalSince(date)) })
    }

    /// The x-axis tick label format, chosen by the selected range (time of
    /// day for 24h, weekday+date for 7d, month+day for 30d).
    private var xAxisFormat: Date.FormatStyle {
        switch range {
        case .day: return .dateTime.hour().minute()
        case .week: return .dateTime.weekday(.abbreviated).month(.abbreviated).day()
        case .month: return .dateTime.month(.abbreviated).day()
        }
    }

    /// Fetches raw chart points for the current `source`/`range`, updating
    /// `points` on success or `errorMessage` on failure. `unit`/
    /// `convertedPoints` are computed, not set here — see their doc
    /// comments.
    private func load() async {
        isLoading = true
        defer { isLoading = false }
        do {
            switch source {
            case .sensecap(let measurementID) where measurementID == RainAccumulation.measurementID:
                // Rain Accumulation can't be plotted as the series SenseCAP
                // reports (a running total since the station was last reset,
                // which only ever climbs). Every point is instead the rain
                // that fell in the 24 hours ending at that point — which is
                // why this fetches a further 24 hours of lead-in history
                // beyond the charted range, and then drops it: the leftmost
                // plotted point needs a full window behind it too. See
                // RainAccumulation.trailingTotals(from:window:displayStart:).
                guard let client else { return }
                let raw = try await client.fetchHistory(
                    measurementID: measurementID,
                    range: range,
                    leadInSeconds: RainAccumulation.trailingWindowSeconds
                )
                points = RainAccumulation.trailingTotals(
                    from: raw,
                    displayStart: Date().addingTimeInterval(-range.spanSeconds)
                )
            case .sensecap(let measurementID):
                guard let client else { return }
                points = try await client.fetchHistory(measurementID: measurementID, range: range)
            case .airQuality(let position):
                points = try await airQualityClient.fetchHistory(latitude: position.latitude, longitude: position.longitude, range: range)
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
