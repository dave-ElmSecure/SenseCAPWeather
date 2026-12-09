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
/// a 24h/7d/30d range picker, the visible window's min/max, zoom (pinch or
/// the zoom buttons; scroll while zoomed), and a smoothed line+area chart with a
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
    /// Rain Accumulation only: the raw since-reset "4213" readings (mm,
    /// ascending, including the 24 hours of lead-in before the charted
    /// range) that `points`' trailing totals were computed from — kept so
    /// the "Total" row can measure the rain in whatever window is on
    /// screen (see `visibleRainTotal`). Empty for every other chart.
    @State private var rawRainPoints: [HistoryPoint] = []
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
    /// How many seconds of the loaded range the chart is zoomed in to
    /// show, or nil when it isn't zoomed (the whole range is visible).
    /// When non-nil, always in [`minimumZoomSpan` (or the full span, if
    /// that's shorter), full span) — `setZoom(span:)` clamps it, and
    /// clears it back to nil rather than store a span covering the whole
    /// range.
    @State private var zoomSpan: TimeInterval?
    /// The leading-edge (earliest) date of the visible window while
    /// zoomed, bound to `.chartScrollPosition(x:)` so the chart writes it
    /// back as the user scrolls. Meaningless while `zoomSpan` is nil
    /// (the chart then isn't scrollable); `resetZoom()` parks it at the
    /// first point's date.
    @State private var scrollPosition: Date = .distantPast
    /// The visible span at the moment the current pinch began, so each
    /// pinch update scales from where it started rather than compounding;
    /// nil when no pinch is in progress.
    @State private var pinchStartSpan: TimeInterval?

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
            return String(localized: "AQI", comment: "Unit for the Air Quality Index chart")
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
                            extremesRow
                                .padding(.horizontal)
                            if isRainAccumulation {
                                rainTotalRow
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
        .chartXScale(domain: fullDomain ?? Date()...Date().addingTimeInterval(60))
        // Scrolling is only switched on while zoomed: a scrollable chart
        // turns a plain drag into a scroll, which would otherwise take the
        // drag-to-inspect crosshair away from an un-zoomed chart.
        .chartScrollableAxes(isZoomed ? .horizontal : [])
        .chartXVisibleDomain(length: max(visibleSpan, 60))
        .chartScrollPosition(x: $scrollPosition)
        .simultaneousGesture(pinchGesture)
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
        // Flexible rather than a fixed 260pt minimum: at the sheet's
        // .medium detent on a smaller iPhone (e.g. iPhone 12), a 260pt
        // floor plus the Min/Max row overflowed the sheet and pushed the
        // range picker up under the navigation bar, where its 1 Week /
        // 1 Month segments could no longer be tapped. 160pt still reads as
        // a chart; it grows to fill the .large detent.
        .frame(minHeight: 160, maxHeight: .infinity)
    }

    /// The shortest window the chart can be zoomed in to: 30 minutes —
    /// about six of SenseCAP's ~5-minute readings, the fewest that still
    /// read as a line rather than a couple of isolated points. Pinching or
    /// tapping zoom-in past this stops here.
    private static let minimumZoomSpan: TimeInterval = 30 * 60

    /// The time span the loaded points cover — first point to last, but
    /// never narrower than one minute, so a single point (or several with
    /// the same timestamp) still gets a non-degenerate x-axis. Nil when
    /// nothing is loaded.
    private var fullDomain: ClosedRange<Date>? {
        guard let first = points.first?.date, let last = points.last?.date else { return nil }
        return first...max(last, first.addingTimeInterval(60))
    }

    /// Length of `fullDomain` in seconds (>= 60), or 0 when nothing is
    /// loaded.
    private var fullSpan: TimeInterval {
        fullDomain.map { $0.upperBound.timeIntervalSince($0.lowerBound) } ?? 0
    }

    /// How many seconds the chart currently shows: `zoomSpan` while
    /// zoomed, otherwise the whole `fullSpan`.
    private var visibleSpan: TimeInterval { zoomSpan ?? fullSpan }

    /// True while the chart is zoomed in (showing less than the whole
    /// loaded range).
    private var isZoomed: Bool { zoomSpan != nil }

    /// The window of time currently on screen — the whole `fullDomain`
    /// when not zoomed, else `visibleSpan` seconds starting at
    /// `scrollPosition` (clamped into the data). Nil when nothing is
    /// loaded.
    private var visibleDomain: ClosedRange<Date>? {
        guard let full = fullDomain else { return nil }
        guard let zoomSpan else { return full }
        let start = clampedStart(scrollPosition, span: zoomSpan)
        return start...start.addingTimeInterval(zoomSpan)
    }

    /// The plotted points (display unit) that fall inside `visibleDomain`
    /// — what's actually on screen right now.
    private var visiblePoints: [HistoryPoint] {
        guard let domain = visibleDomain else { return [] }
        return convertedPoints.filter { domain.contains($0.date) }
    }

    /// Keeps a window of `span` seconds starting at `start` inside
    /// `fullDomain`.
    ///
    /// - Parameters:
    ///   - start: The proposed leading-edge date.
    ///   - span: The window's length in seconds; expected to be <=
    ///     `fullSpan`.
    /// - Returns: `start` moved just far enough that the window neither
    ///   begins before the first point nor ends after the last one
    ///   (`start` itself if nothing is loaded).
    private func clampedStart(_ start: Date, span: TimeInterval) -> Date {
        guard let full = fullDomain else { return start }
        let latestStart = max(full.upperBound.addingTimeInterval(-span), full.lowerBound)
        return min(max(start, full.lowerBound), latestStart)
    }

    /// Zooms to show `requested` seconds, keeping the middle of the
    /// current view in the middle.
    ///
    /// - Parameter requested: Desired visible span in seconds; any value.
    ///   Clamped to [`minimumZoomSpan` (or `fullSpan` if shorter),
    ///   `fullSpan`]; anything that reaches the full span un-zooms
    ///   entirely (same as `resetZoom()`).
    private func setZoom(span requested: TimeInterval) {
        guard let current = visibleDomain else { return }
        let full = fullSpan
        let span = min(max(requested, min(Self.minimumZoomSpan, full)), full)
        guard span < full else {
            resetZoom()
            return
        }
        let center = current.lowerBound.addingTimeInterval(current.upperBound.timeIntervalSince(current.lowerBound) / 2)
        zoomSpan = span
        scrollPosition = clampedStart(center.addingTimeInterval(-span / 2), span: span)
    }

    /// Un-zooms back to the whole loaded range — called by the Reset
    /// button, by zooming all the way out, and after every load (so a new
    /// range never opens zoomed into the previous one's window).
    private func resetZoom() {
        zoomSpan = nil
        pinchStartSpan = nil
        scrollPosition = points.first?.date ?? .distantPast
    }

    /// Pinch-to-zoom (touch on iOS, trackpad on macOS): spreading fingers
    /// shows less time, pinching shows more. Scales from the span the
    /// pinch started at, so one continuous pinch is one smooth zoom.
    private var pinchGesture: some Gesture {
        MagnifyGesture()
            .onChanged { value in
                let startSpan = pinchStartSpan ?? visibleSpan
                pinchStartSpan = startSpan
                setZoom(span: startSpan / max(value.magnification, 0.01))
            }
            .onEnded { _ in pinchStartSpan = nil }
    }

    /// The lowest and highest values currently on screen, in the selected
    /// display unit — the min/max of `visiblePoints`, so they follow the
    /// zoom/scroll position, and cover the whole selected range when not
    /// zoomed. For Rain Accumulation these are the trailing 24-hour totals
    /// the chart plots, not SenseCAP's raw since-reset counter.
    ///
    /// - Returns: `(min, max)`, or nil when no plotted point falls inside
    ///   the visible window. `min <= max` always.
    private var extremes: (min: Double, max: Double)? {
        let values = visiblePoints.map(\.value)
        guard let low = values.min(), let high = values.max() else { return nil }
        return (low, high)
    }

    /// Rain Accumulation only: the rain that fell during the stretch of
    /// time currently on screen — the whole selected range un-zoomed, or
    /// just the zoomed-in window — in the selected display unit, so it
    /// follows every zoom and scroll the same way `extremes` does. Measured
    /// from the raw readings (`rawRainPoints`), not the plotted trailing
    /// 24-hour totals; see `RainAccumulation.total(from:in:)`.
    ///
    /// - Returns: The total (>= 0) in the display unit, or nil when this
    ///   isn't a Rain Accumulation chart or no reading falls in the
    ///   visible window.
    private var visibleRainTotal: Double? {
        guard isRainAccumulation, let domain = visibleDomain,
              let totalMM = RainAccumulation.total(from: rawRainPoints, in: domain) else {
            return nil
        }
        return ReadingFormatter.chartValue(measurementID: RainAccumulation.measurementID, rawValue: totalMM, fallbackUnit: "", preferences: preferences).value
    }

    /// Rain Accumulation only: the row under Min/Max showing
    /// `visibleRainTotal` — the rain that fell across exactly what the
    /// chart is showing ("—" if the visible window holds no readings).
    private var rainTotalRow: some View {
        HStack(spacing: 6) {
            Label("Total for period shown", systemImage: "drop.fill")
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(visibleRainTotal.map(formatExtreme) ?? "—")
                .font(.headline)
                .monospacedDigit()
        }
        .accessibilityElement(children: .combine)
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

    /// The row above the chart: Min on the left, Max on the right, and the
    /// zoom controls (zoom in, zoom out, reset) between them. Min/Max show
    /// "—" when the visible window happens to hold no points.
    private var extremesRow: some View {
        HStack {
            extremeLabel(title: "Min", value: extremes?.min, systemImage: "arrow.down")
            Spacer()
            zoomControls
            Spacer()
            extremeLabel(title: "Max", value: extremes?.max, systemImage: "arrow.up")
        }
    }

    /// Zoom-in / zoom-out / reset buttons — the non-gesture way to zoom
    /// (and the only way on a Mac without a trackpad). Zoom in halves the
    /// visible span, zoom out doubles it, reset (counter-clockwise arrow)
    /// shows the whole range again; each is disabled at its limit. All
    /// icons, no text, so the row stays one line on the narrowest iPhone.
    private var zoomControls: some View {
        HStack(spacing: 6) {
            Button {
                setZoom(span: visibleSpan / 2)
            } label: {
                Image(systemName: "plus.magnifyingglass")
            }
            .disabled(visibleSpan <= min(Self.minimumZoomSpan, fullSpan))
            .accessibilityLabel("Zoom in")

            Button {
                setZoom(span: visibleSpan * 2)
            } label: {
                Image(systemName: "minus.magnifyingglass")
            }
            .disabled(!isZoomed)
            .accessibilityLabel("Zoom out")

            Button {
                resetZoom()
            } label: {
                Image(systemName: "arrow.counterclockwise")
            }
            .disabled(!isZoomed)
            .accessibilityLabel("Reset zoom")
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
        // Never squeezed: on a narrow phone a text "Reset" button here
        // used to wrap one letter per line, making this row tall enough
        // to push the range picker up under the navigation bar.
        .fixedSize()
    }

    /// One end of `extremesRow` — a caption-sized title over the
    /// formatted value.
    ///
    /// - Parameters:
    ///   - title: "Min" or "Max".
    ///   - value: The figure to show, in the display unit, or nil to show
    ///     "—" (no points in the visible window).
    ///   - systemImage: SF Symbol shown beside `title`.
    /// - Returns: A small two-line label.
    private func extremeLabel(title: LocalizedStringKey, value: Double?, systemImage: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Label(title, systemImage: systemImage)
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(value.map(formatExtreme) ?? "—")
                .font(.headline)
                .monospacedDigit()
                .lineLimit(1)
                .minimumScaleFactor(0.7)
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

    /// The x-axis tick label format: time of day for a 24h view,
    /// weekday+day-of-month up to about a week and a half, month+day
    /// beyond that.
    /// Un-zoomed, this goes by the *selected* range (not the data's own
    /// span — a newly provisioned station may only have a day of history
    /// even under "1 Week", and that should still read as dates); zoomed,
    /// by `zoomSpan`, so zooming deep into a month shows times of day.
    private var xAxisFormat: Date.FormatStyle {
        let span = zoomSpan ?? range.spanSeconds
        if span <= 36 * 3600 {
            return .dateTime.hour().minute()
        } else if span <= 10 * 24 * 3600 {
            // "Sun 22" rather than "Sun, Nov 22": a week view gets a tick
            // per day, and seven of the longer labels overlap on an
            // iPhone-12-width screen.
            return .dateTime.weekday(.abbreviated).day()
        } else {
            return .dateTime.month(.abbreviated).day()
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
                rawRainPoints = raw
            case .sensecap(let measurementID):
                guard let client else { return }
                points = try await client.fetchHistory(measurementID: measurementID, range: range)
                rawRainPoints = []
            case .airQuality(let position):
                points = try await airQualityClient.fetchHistory(latitude: position.latitude, longitude: position.longitude, range: range)
                rawRainPoints = []
            }
            errorMessage = nil
            resetZoom()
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
    HistoryChartView(source: .sensecap(measurementID: "4097"), label: "Temperature")
        .environment(CredentialsStore())
}
