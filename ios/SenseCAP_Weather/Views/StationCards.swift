import SwiftUI

/// The cards under the dashboard's tile grid: Sun & Moon, Derived, Records
/// and Wind Rose. Mirrors apache/cgi-bin/_dashboard_cards.py. Each card shows
/// a short note instead of its content when its inputs are missing.

/// The rounded card container every station card uses: title, then content.
struct StationCard<Content: View>: View {
    /// The card's heading — a localization key, so a literal title is
    /// translated through Localizable.xcstrings.
    let title: LocalizedStringKey
    /// The card's body.
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.headline)
            content
        }
        .padding()
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
    }
}

/// One label/value row of a card.
struct CardRow: View {
    /// Left-hand label — a localization key, so a literal label is
    /// translated through Localizable.xcstrings.
    let label: LocalizedStringKey
    /// Right-hand value.
    let value: String
    /// Optional secondary text after the value (e.g. a record's date).
    var detail: String? = nil

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label).foregroundStyle(.secondary)
            Spacer(minLength: 8)
            Text(value).fontWeight(.semibold).monospacedDigit()
            if let detail {
                Text(detail).font(.caption).foregroundStyle(.secondary)
            }
        }
        .font(.subheadline)
    }
}

/// Shared formatting for the cards.
enum CardFormat {
    /// "7:34 AM"-style local time, or "—".
    static func clock(_ date: Date?) -> String {
        date?.formatted(date: .omitted, time: .shortened) ?? "\u{2014}"
    }

    /// A "yyyy-MM-dd" day key as "Jul 14, 2026".
    static func day(_ key: String) -> String {
        let parser = DateFormatter()
        parser.calendar = Calendar(identifier: .gregorian)
        parser.dateFormat = "yyyy-MM-dd"
        guard let date = parser.date(from: key) else { return key }
        return date.formatted(.dateTime.month(.abbreviated).day().year())
    }

    /// "9h 46m" (in the user's language), or "—".
    static func duration(_ seconds: TimeInterval?) -> String {
        guard let seconds else { return "\u{2014}" }
        let minutes = Int((seconds / 60).rounded())
        return String(localized: "\(minutes / 60)h \(String(format: "%02d", minutes % 60))m",
                      comment: "Day length: hours, then zero-padded minutes, e.g. \"9h 46m\"")
    }

    /// A °C value in the chosen unit, e.g. "105.8 °F".
    static func temperature(_ celsius: Double, _ unit: TemperatureUnit) -> String {
        "\(ReadingFormatter.formatValue((unit.convert(celsius: celsius) * 10).rounded() / 10)) \(unit.symbol)"
    }

    /// Heating/cooling degree days, e.g. "22.7 / 0.0 °F·d".
    static func degreeDays(_ heating: Double, _ cooling: Double, _ unit: TemperatureUnit) -> String {
        let scale = unit == .fahrenheit ? 1.8 : 1.0
        let suffix = unit == .fahrenheit ? "°F·d" : "°C·d"
        return String(format: "%.1f / %.1f %@", heating * scale, cooling * scale, suffix)
    }
}

/// The Moon's lit portion: half an ellipse terminator whose x-radius is
/// |cos(elongation)| of the radius, lit on the right while waxing.
struct MoonShape: Shape {
    /// Degrees east of the Sun, 0 new … 180 full.
    let elongation: Double

    func path(in rect: CGRect) -> Path {
        let r = min(rect.width, rect.height) / 2
        let c = CGPoint(x: rect.midX, y: rect.midY)
        let rx = abs(cos(elongation * .pi / 180)) * r
        let waxing = elongation < 180
        let gibbous = elongation > 90 && elongation < 270
        var path = Path()
        // Outer limb: the right half while waxing, the left half while waning.
        path.addArc(center: c, radius: r, startAngle: .degrees(-90), endAngle: .degrees(90), clockwise: !waxing)
        // Terminator, back from bottom to top: bulging toward the lit side
        // for a crescent, away from it for a gibbous moon.
        let bulgeRight = waxing != gibbous
        let steps = 32
        for i in 0...steps {
            let a = Double.pi * Double(i) / Double(steps)          // 0 at bottom … π at top
            let x = c.x + (bulgeRight ? 1 : -1) * rx * sin(a)
            let y = c.y + r * cos(a)
            path.addLine(to: CGPoint(x: x, y: y))
        }
        path.closeSubpath()
        return path
    }
}

/// Sunrise/sunset, day length, moonrise/moonset and phase for the station.
struct SunMoonCard: View {
    /// The station's position, or nil if SenseCAP has none on file.
    let position: DevicePosition?

    var body: some View {
        StationCard(title: "Sun & Moon") {
            if let position {
                // Recomputed each minute so the day rolls over at midnight.
                TimelineView(.periodic(from: .now, by: 60)) { context in
                    let s = Astronomy.summary(latitude: position.latitude, longitude: position.longitude,
                                              now: context.date)
                    VStack(alignment: .leading, spacing: 6) {
                        CardRow(label: "Sunrise", value: event(s.sun, s.sun.rise))
                        CardRow(label: "Sunset", value: event(s.sun, s.sun.set))
                        CardRow(label: "Day length", value: CardFormat.duration(s.dayLengthSeconds))
                        CardRow(label: "Moonrise", value: event(s.moon, s.moon.rise))
                        CardRow(label: "Moonset", value: event(s.moon, s.moon.set))
                        HStack(spacing: 12) {
                            ZStack {
                                Circle().fill(.gray.opacity(0.35))
                                MoonShape(elongation: s.phase.elongation).fill(Color(red: 0.95, green: 0.9, blue: 0.72))
                            }
                            .frame(width: 40, height: 40)
                            .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(s.phase.name).font(.subheadline.weight(.semibold))
                                Text("\(Int((s.phase.illumination * 100).rounded()))% lit · full \(s.nextFull.formatted(.dateTime.month(.abbreviated).day())) · new \(s.nextNew.formatted(.dateTime.month(.abbreviated).day()))")
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        .padding(.top, 4)
                    }
                }
            } else {
                Text("Station position unavailable.").font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    /// A rise/set time, or why there isn't one today.
    private func event(_ body: Astronomy.RiseSet, _ date: Date?) -> String {
        if let date { return CardFormat.clock(date) }
        if body.upAllDay { return String(localized: "Up all day", comment: "Sun/Moon never sets today") }
        if body.downAllDay { return String(localized: "Down all day", comment: "Sun/Moon never rises today") }
        return String(localized: "None today", comment: "No moonrise/moonset today")
    }
}

/// Heat index, wind chill, degree days and ET₀.
struct DerivedCard: View {
    /// Current raw values keyed by measurement_id.
    let values: [String: Double]
    /// Temperature's 24-hour range, °C.
    let temperatureRange: ValueRange?
    /// Station latitude (for ET₀), or nil.
    let latitude: Double?
    /// The records (for month-to-date degree days), or nil.
    let records: StationRecords?

    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature

    var body: some View {
        StationCard(title: "Derived") {
            let heat = DerivedValues.heatIndexC(airC: values["4097"], humidity: values["4098"])
            let chill = DerivedValues.windChillC(airC: values["4097"], windMetersPerSecond: values["4105"])
            CardRow(label: "Heat index", value: heat.map { CardFormat.temperature($0, temperatureUnit) } ?? "\u{2014}")
            CardRow(label: "Wind chill", value: chill.map { CardFormat.temperature($0, temperatureUnit) } ?? "\u{2014}")
            if let range = temperatureRange {
                let dd = DerivedValues.degreeDays(minC: range.min, maxC: range.max)
                CardRow(label: "Heat / cool deg. days", value: CardFormat.degreeDays(dd.heating, dd.cooling, temperatureUnit))
                if let latitude {
                    let doy = Calendar.current.ordinality(of: .day, in: .year, for: Date()) ?? 1
                    let et0 = DerivedValues.hargreavesET0(minC: range.min, maxC: range.max, latitude: latitude, dayOfYear: doy)
                    CardRow(label: "ET\u{2080} (Hargreaves)", value: String(localized: "\(String(format: "%.1f", et0)) mm/day",
                                                                                    comment: "Evapotranspiration, millimetres per day"))
                }
            }
            if let records, records.dayCount > 0 {
                CardRow(label: "Deg. days this month",
                        value: CardFormat.degreeDays(records.monthHeating, records.monthCooling, temperatureUnit))
            }
        }
    }
}

/// Highest/lowest temperature, top gust and wettest day.
struct RecordsCard: View {
    /// The records, or nil before the first computation.
    let records: StationRecords?

    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed

    var body: some View {
        StationCard(title: "Records") {
            if let records, records.dayCount > 0 {
                row("Highest", records.high) { CardFormat.temperature($0, temperatureUnit) }
                row("Lowest", records.low) { CardFormat.temperature($0, temperatureUnit) }
                row("Top gust", records.gust) {
                    "\(ReadingFormatter.formatValue((speedUnit.convert(metersPerSecond: $0) * 10).rounded() / 10)) \(speedUnit.symbol)"
                }
                row("Wettest day", records.wettest) { String(format: "%.1f mm", $0) }
                Text("Over \(records.dayCount) days since \(CardFormat.day(records.since ?? "")).",
                     comment: "Records card footer; the count is pluralised in Localizable.xcstrings")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Text("Building history from SenseCAP — check back after a few refreshes.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    /// One record row: value and date, or a dash.
    private func row(_ label: LocalizedStringKey, _ entry: StationRecords.Entry?, format: (Double) -> String) -> CardRow {
        guard let entry else { return CardRow(label: label, value: "\u{2014}") }
        return CardRow(label: label, value: format(entry.value), detail: CardFormat.day(entry.day))
    }
}

/// The wind as a rose of stacked wedges, over a picked range: 24 hours
/// (the dashboard's own daily fetch), 7 days or 30 days (fetched here on
/// demand through `SenseCAPClient.fetchWindRose(range:)`). The pick is
/// remembered across launches.
struct WindRoseCard: View {
    /// The last 24 hours' binned wind, or nil before it loads (and while
    /// it has failed to load). An empty day loads as a rose with
    /// `total == 0`, not nil, so it reads as "No wind readings" rather
    /// than as still loading.
    let rose: WindRose?
    /// Whether the dashboard's 24-hour fetch failed with no earlier result
    /// to fall back on — `rose` is then nil but won't arrive, so the card
    /// says so instead of spinning. Defaults to false.
    var dayFailed = false
    /// Client for the longer ranges, or nil without credentials.
    let client: SenseCAPClient?

    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed
    /// The picked range (a `HistoryRange` raw value), remembered across launches.
    @AppStorage("windRoseRange") private var rangeRaw = HistoryRange.day.rawValue
    /// Fetched 7-day/30-day roses and when each was fetched.
    @State private var fetched: [HistoryRange: (rose: WindRose, at: Date)] = [:]
    /// Whether a longer range is loading.
    @State private var loading = false
    /// Whether the last longer-range fetch failed (and nothing is cached).
    @State private var failed = false

    /// A fetched longer-range rose is reused for this long, seconds, before
    /// re-selecting the range fetches it again.
    static let refetchAfter: TimeInterval = 10 * 60

    /// Band colours, light (gentle) to dark (strong), as on the web page.
    static let bandColors: [Color] = [
        Color(red: 0.73, green: 0.83, blue: 0.96), Color(red: 0.53, green: 0.71, blue: 0.93),
        Color(red: 0.31, green: 0.58, blue: 0.88), Color(red: 0.16, green: 0.44, blue: 0.76),
        Color(red: 0.09, green: 0.28, blue: 0.54),
    ]

    /// What the card's body shows below the range picker.
    enum Display: Equatable {
        /// The rose chart, legend and prevailing-wind line.
        case chart
        /// A spinner: the picked range is still loading.
        case loading
        /// "Couldn't load the last …": the picked range failed to load.
        case failed
        /// "No wind readings in the last …": loaded, but no wind samples.
        case empty
    }

    /// Decides what the card shows. Pure, so it's unit-tested directly.
    ///
    /// - Parameters:
    ///   - shown: The rose for the picked range, or nil if it hasn't loaded.
    ///   - range: The picked range.
    ///   - loading: Whether a longer (7/30-day) range is being fetched.
    ///   - failed: Whether the last longer-range fetch failed with nothing cached.
    ///   - dayFailed: Whether the dashboard's 24-hour fetch failed with
    ///     nothing to fall back on (only consulted for `.day`).
    /// - Returns: `.chart` whenever there's a rose with at least one sample
    ///   (dimmed while a refetch runs); otherwise `.loading` while a fetch
    ///   is outstanding, `.failed` after one failed, and `.empty` once a
    ///   rose loaded with no samples.
    static func display(shown: WindRose?, range: HistoryRange, loading: Bool,
                        failed: Bool, dayFailed: Bool) -> Display {
        if let shown, shown.total > 0 { return .chart }
        if loading { return .loading }
        if range == .day && shown == nil { return dayFailed ? .failed : .loading }
        if failed { return .failed }
        return .empty
    }

    /// The picked range (24 hours if the stored value is unrecognised).
    private var range: HistoryRange { HistoryRange(rawValue: rangeRaw) ?? .day }

    /// The rose for the picked range, or nil while it hasn't loaded.
    private var shownRose: WindRose? { range == .day ? rose : fetched[range]?.rose }

    /// The window's name in "No wind readings in the last …", in the
    /// user's language.
    private var spanName: String {
        switch range {
        case .day: return String(localized: "24 hours", comment: "Wind rose window, as in \"the last 24 hours\"")
        case .week: return String(localized: "7 days", comment: "Wind rose window, as in \"the last 7 days\"")
        case .month: return String(localized: "30 days", comment: "Wind rose window, as in \"the last 30 days\"")
        }
    }

    /// Legend labels in the chosen speed unit, e.g. "1–3.9 kn".
    private var bandLabels: [String] {
        let edges = WindRose.speedBandsMPS.map { speedUnit.convert(metersPerSecond: $0) }
        func fmt(_ v: Double) -> String { v >= 10 || v == v.rounded() ? String(format: "%.0f", v) : String(format: "%.1f", v) }
        var labels = zip(edges, edges.dropFirst()).map { "\(fmt($0))\u{2013}\(fmt($1)) \(speedUnit.symbol)" }
        labels.append("\u{2265} \(fmt(edges.last ?? 0)) \(speedUnit.symbol)")
        return labels
    }

    var body: some View {
        StationCard(title: "Wind Rose") {
            Picker("Range", selection: $rangeRaw) {
                ForEach(HistoryRange.allCases) { range in
                    Text(range.label).tag(range.rawValue)
                }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            switch Self.display(shown: shownRose, range: range, loading: loading,
                                failed: failed, dayFailed: dayFailed) {
            case .chart:
                // display(...) returns .chart only for a non-nil rose.
                let shown = shownRose!
                WindRoseChart(rose: shown)
                    .frame(maxWidth: 240, maxHeight: 240)
                    .frame(maxWidth: .infinity)
                    .opacity(loading ? 0.5 : 1)
                    .accessibilityLabel("Wind rose, last \(spanName)")
                FlowLegend(labels: bandLabels)
                let calm = Int((100 * Double(shown.calm) / Double(shown.total)).rounded())
                let prevailing = shown.prevailingSector.map {
                    String(localized: "Mostly from \(MeasurementInfo.localizedCompassPoint(WindRose.sectorNames[$0]))",
                           comment: "Wind rose: the prevailing wind's compass direction")
                } ?? String(localized: "Calm", comment: "Wind rose: no prevailing direction")
                Text("\(prevailing) · calm \(calm)%", comment: "Wind rose footer: prevailing wind, then the share of calm readings")
                    .font(.caption).foregroundStyle(.secondary)
            case .loading:
                ProgressView().frame(maxWidth: .infinity, minHeight: 120)
            case .failed:
                Text("Couldn\u{2019}t load the last \(spanName) right now.").font(.caption).foregroundStyle(.secondary)
            case .empty:
                Text("No wind readings in the last \(spanName).").font(.caption).foregroundStyle(.secondary)
            }
        }
        .task(id: rangeRaw) { await loadIfNeeded() }
    }

    /// Fetches the picked longer range unless a recent copy is cached.
    /// Keeps a stale copy on screen (dimmed) while refetching, and keeps it
    /// if the refetch fails.
    private func loadIfNeeded() async {
        let range = self.range
        failed = false
        guard range != .day, let client else { return }
        if let cached = fetched[range], Date().timeIntervalSince(cached.at) < Self.refetchAfter { return }
        loading = true
        defer { if range == self.range { loading = false } }
        do {
            let rose = try await client.fetchWindRose(range: range)
            fetched[range] = (rose, Date())
        } catch {
            if !Task.isCancelled, range == self.range, fetched[range] == nil { failed = true }
        }
    }
}

/// Colour key for the wind rose's speed bands.
private struct FlowLegend: View {
    /// One label per band.
    let labels: [String]

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 80), spacing: 6)], alignment: .leading, spacing: 4) {
            ForEach(Array(labels.enumerated()), id: \.offset) { index, label in
                HStack(spacing: 4) {
                    RoundedRectangle(cornerRadius: 2).fill(WindRoseCard.bandColors[index]).frame(width: 10, height: 10)
                    Text(label).font(.caption2).foregroundStyle(.secondary)
                }
            }
        }
    }
}

/// The rose itself: rings at 25/50/75/100 % of the busiest sector, compass
/// letters, and one wedge per non-empty (sector, band).
struct WindRoseChart: View {
    /// The binned wind.
    let rose: WindRose

    var body: some View {
        Canvas { context, size in
            let c = CGPoint(x: size.width / 2, y: size.height / 2)
            let outer = min(size.width, size.height) / 2 - 16
            let inner: CGFloat = 5
            for fraction in [0.25, 0.5, 0.75, 1.0] {
                let r = inner + (outer - inner) * fraction
                context.stroke(Path(ellipseIn: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r)),
                               with: .color(.gray.opacity(0.3)), lineWidth: 1)
            }
            for (i, letter) in ["N", "E", "S", "W"].enumerated() {
                let a = Double(i) * .pi / 2
                let p = CGPoint(x: c.x + (outer + 9) * sin(a), y: c.y - (outer + 9) * cos(a))
                context.draw(Text(MeasurementInfo.localizedCompassPoint(letter)).font(.caption2).foregroundStyle(.secondary), at: p)
            }
            let peak = Double(rose.sectors.map { $0.reduce(0, +) }.max() ?? 1)
            let width = 360.0 / Double(WindRose.sectorCount)
            for (index, bands) in rose.sectors.enumerated() {
                let a0 = Double(index) * width - width / 2 + 1.5
                let a1 = Double(index) * width + width / 2 - 1.5
                var r = inner
                for (band, count) in bands.enumerated() where count > 0 {
                    let next = r + (outer - inner) * CGFloat(Double(count) / max(peak, 1))
                    var wedge = Path()
                    // Bearings are clockwise from north; SwiftUI angles are clockwise from east.
                    wedge.addArc(center: c, radius: next, startAngle: .degrees(a0 - 90), endAngle: .degrees(a1 - 90), clockwise: false)
                    wedge.addArc(center: c, radius: r, startAngle: .degrees(a1 - 90), endAngle: .degrees(a0 - 90), clockwise: true)
                    wedge.closeSubpath()
                    context.fill(wedge, with: .color(WindRoseCard.bandColors[band]))
                    r = next
                }
            }
        }
        .aspectRatio(1, contentMode: .fit)
    }
}
