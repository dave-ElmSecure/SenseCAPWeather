import SwiftUI
import WidgetKit

/// The station widget, shared by the iOS/iPadOS Home Screen and Lock Screen
/// widget extension, the macOS widget extension, and the watchOS
/// complication extension. Each of those targets compiles this file against
/// its own app's `Models/`, `Networking/` and `Formatting/`, which share the
/// same API (`SenseCAPClient`, `Reading`, `ReadingFormatter`, `Astronomy`,
/// `WidgetConfigStore`).
///
/// The widget fetches SenseCAP itself, with the credentials the app shares
/// through the keychain (see WidgetConfig.swift). SenseCAP refreshes the
/// latest reading about every 5 minutes, but WidgetKit budgets reloads, so
/// the timeline asks for one every `refreshMinutes`.

/// How often the widget asks for a new timeline, minutes.
let weatherWidgetRefreshMinutes = 15

/// One point on the widget's timeline.
struct WeatherEntry: TimelineEntry {
    /// When this entry should be shown.
    let date: Date
    /// The latest readings, keyed by measurement_id (empty if unavailable).
    let values: [String: Double]
    /// When the newest reading was taken.
    let readingTime: Date?
    /// Display units.
    let units: UnitPreferences
    /// Today's sunrise/sunset/moon, if the station position is known.
    let sun: Astronomy.DaySummary?
    /// Why there's nothing to show: nil when `values` is filled in.
    let problem: String?

    /// A fixed entry for the widget gallery and placeholders.
    static let sample = WeatherEntry(
        date: Date(), values: ["4097": 18.4, "4098": 62, "4105": 3.1, "4104": 225, "4213": 2.3, "4101": 101_420, "4190": 3],
        readingTime: Date(), units: .default,
        sun: Astronomy.summary(latitude: 47.6, longitude: -122.3), problem: nil)
}

/// Carries WidgetKit's completion handler into a `Task`. WidgetKit's
/// `TimelineProvider` predates Swift concurrency, so its handlers aren't
/// `Sendable`; each is called exactly once, from that one task.
private struct CompletionBox<T>: @unchecked Sendable {
    /// The wrapped handler.
    let call: (T) -> Void
}

/// Builds the widget's timeline from SenseCAP.
struct WeatherProvider: TimelineProvider {
    func placeholder(in context: Context) -> WeatherEntry { .sample }

    func getSnapshot(in context: Context, completion: @escaping (WeatherEntry) -> Void) {
        if context.isPreview {
            completion(.sample)
            return
        }
        let box = CompletionBox(call: completion)
        Task { box.call(await Self.loadEntry()) }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<WeatherEntry>) -> Void) {
        let box = CompletionBox(call: completion)
        Task {
            let entry = await Self.loadEntry()
            let next = Calendar.current.date(byAdding: .minute, value: weatherWidgetRefreshMinutes, to: Date()) ?? Date()
            box.call(Timeline(entries: [entry], policy: .after(next)))
        }
    }

    /// Fetches the latest readings with the shared config.
    ///
    /// - Returns: An entry with values, or with `problem` set (no config yet,
    ///   or the fetch failed).
    static func loadEntry() async -> WeatherEntry {
        guard let config = WidgetConfigStore.load() else {
            return WeatherEntry(date: Date(), values: [:], readingTime: nil, units: .default, sun: nil,
                                problem: String(localized: "Open SenseCAP Weather to set up"))
        }
        let sun = config.latitude.flatMap { lat in
            config.longitude.map { Astronomy.summary(latitude: lat, longitude: $0) }
        }
        do {
            let readings = try await SenseCAPClient(credentials: config.credentials).fetchLatestReadings()
            let values = Dictionary(readings.map { ($0.measurementID, $0.value) }, uniquingKeysWith: { a, _ in a })
            return WeatherEntry(date: Date(), values: values, readingTime: readings.map(\.time).max(),
                                units: config.unitPreferences, sun: sun, problem: nil)
        } catch {
            return WeatherEntry(date: Date(), values: [:], readingTime: nil, units: config.unitPreferences, sun: sun,
                                problem: String(localized: "Can't reach SenseCAP"))
        }
    }
}

/// Formatting helpers shared by the widget views.
extension WeatherEntry {
    /// One measurement formatted per `units` (e.g. "64.2 °F"), or "—".
    func display(_ id: String) -> String {
        guard let value = values[id] else { return "\u{2014}" }
        let info = MeasurementInfo.info(for: id)
        return ReadingFormatter.displayString(measurementID: id, value: value, unit: info.unit, preferences: units)
    }

    /// The temperature as a whole number with a degree sign, e.g. "64°".
    var shortTemperature: String {
        guard let c = values["4097"] else { return "\u{2014}" }
        return "\(Int(units.temperature.convert(celsius: c).rounded()))°"
    }

    /// The 16 compass points, clockwise from north (22.5° apart).
    static let compassPoints = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                                "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]

    /// The wind as "SW 6 kn", or "—".
    var wind: String {
        guard let speed = values["4105"] else { return "\u{2014}" }
        let converted = units.speed.convert(metersPerSecond: speed)
        let direction = values["4104"].map { MeasurementInfo.localizedCompassPoint(Self.compassPoints[Int((($0.truncatingRemainder(dividingBy: 360)) + 11.25) / 22.5) % 16]) + " " } ?? ""
        return "\(direction)\(String(format: "%.0f", converted)) \(units.speed.symbol)"
    }

    /// "↑ 7:34 AM  ↓ 4:20 PM", or nil without a position.
    var sunLine: String? {
        guard let sun else { return nil }
        let rise = sun.sun.rise?.formatted(date: .omitted, time: .shortened) ?? "\u{2014}"
        let set = sun.sun.set?.formatted(date: .omitted, time: .shortened) ?? "\u{2014}"
        return "\u{2191}\(rise)  \u{2193}\(set)"
    }
}

/// The widget's views, one per family.
struct WeatherWidgetView: View {
    /// The entry to draw.
    let entry: WeatherEntry
    @Environment(\.widgetFamily) private var family

    var body: some View {
        Group {
            if let problem = entry.problem {
                problemView(problem)
            } else {
                switch family {
                #if os(iOS) || os(macOS)
                case .systemSmall: small
                case .systemMedium, .systemLarge, .systemExtraLarge: medium
                #endif
                case .accessoryCircular: circular
                case .accessoryInline: Text("\(entry.shortTemperature) \(entry.wind)")
                #if os(watchOS)
                case .accessoryCorner: corner
                #endif
                default: rectangular
                }
            }
        }
        .containerBackground(for: .widget) { Color.clear }
    }

    /// Shown when there's no data, in every family.
    private func problemView(_ text: String) -> some View {
        VStack(spacing: 4) {
            Image(systemName: "cloud.sun")
            Text(text).font(.caption2).multilineTextAlignment(.center)
        }
    }

    /// Small: big temperature, humidity and wind, reading time.
    private var small: some View {
        VStack(alignment: .leading, spacing: 4) {
            Label("Station", systemImage: "thermometer").font(.caption).foregroundStyle(.secondary)
            Text(entry.display("4097")).font(.title.weight(.semibold)).minimumScaleFactor(0.6)
            Text("\(entry.display("4098")) · \(entry.wind)").font(.caption).lineLimit(1).minimumScaleFactor(0.7)
            Spacer(minLength: 0)
            if let time = entry.readingTime {
                Text(time, style: .time).font(.caption2).foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// Medium: temperature beside a grid of the other headline values and the sun times.
    private var medium: some View {
        HStack(alignment: .top, spacing: 16) {
            small
            VStack(alignment: .leading, spacing: 5) {
                row("drop.fill", "Rain 24h", entry.display("4213"))
                row("gauge.with.dots.needle.33percent", "Pressure", entry.display("4101"))
                row("sun.max.fill", "UV", entry.display("4190"))
                if let sunLine = entry.sunLine {
                    row("sun.horizon.fill", "Sun", sunLine)
                }
            }
            .font(.caption)
        }
    }

    /// One labelled line of the medium widget.
    private func row(_ icon: String, _ label: LocalizedStringKey, _ value: String) -> some View {
        HStack(spacing: 6) {
            Image(systemName: icon).foregroundStyle(.tint).frame(width: 14)
            Text(label).foregroundStyle(.secondary)
            Spacer(minLength: 4)
            Text(value).fontWeight(.medium).lineLimit(1).minimumScaleFactor(0.7)
        }
    }

    /// Lock Screen / complication circle: temperature in a ring.
    private var circular: some View {
        ZStack {
            AccessoryWidgetBackground()
            VStack(spacing: 0) {
                Image(systemName: "thermometer.medium").font(.caption2)
                Text(entry.shortTemperature).font(.title3.weight(.semibold)).minimumScaleFactor(0.6)
            }
        }
    }

    /// Lock Screen / complication rectangle: temperature, wind, rain.
    private var rectangular: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text("\(entry.display("4097"))").font(.headline).widgetAccentable()
            Text("Wind \(entry.wind)").font(.caption)
            Text("Rain \(entry.display("4213"))").font(.caption)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    #if os(watchOS)
    /// Watch corner complication: temperature, with the wind on the curve.
    private var corner: some View {
        Text(entry.shortTemperature)
            .font(.title3.weight(.semibold))
            .widgetLabel { Text(entry.wind) }
    }
    #endif
}

/// The widget definition.
struct WeatherWidget: Widget {
    /// The widget's kind identifier.
    static let kind = "SenseCAPWeatherWidget"

    /// The sizes offered on each platform.
    private static var families: [WidgetFamily] {
        #if os(watchOS)
        return [.accessoryCircular, .accessoryRectangular, .accessoryInline, .accessoryCorner]
        #elseif os(macOS)
        return [.systemSmall, .systemMedium]
        #else
        return [.systemSmall, .systemMedium, .accessoryCircular, .accessoryRectangular, .accessoryInline]
        #endif
    }

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: Self.kind, provider: WeatherProvider()) { entry in
            WeatherWidgetView(entry: entry)
        }
        .configurationDisplayName("Weather Station")
        .description("Your SenseCAP station's latest temperature, wind and rain.")
        .supportedFamilies(Self.families)
    }
}

/// The extension's entry point.
@main
struct WeatherWidgetBundle: WidgetBundle {
    var body: some Widget {
        WeatherWidget()
    }
}
