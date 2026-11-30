import Foundation

/// One local day's summary for the Records card: high, low, top gust and
/// rain, in SenseCAP's raw units (°C, m/s, mm). A missing field means the
/// day had no readings for it. Mirrors apache/cgi-bin/_records.py's day dict.
struct DayRecord: Codable, Equatable {
    /// Highest Air Temperature, °C.
    var tmax: Double?
    /// Lowest Air Temperature, °C.
    var tmin: Double?
    /// Highest Peak Wind Gust, m/s.
    var gust: Double?
    /// Rain: the sum of the non-negative steps in Rain Accumulation, mm.
    var rain: Double?

    /// True when the day had no data at all.
    var isEmpty: Bool { tmax == nil && tmin == nil && gust == nil && rain == nil }

    /// Summarizes the readings in [start, end).
    ///
    /// - Parameters:
    ///   - series: Readings by measurement_id, each ascending by date.
    ///   - start: The day's local midnight.
    ///   - end: The next local midnight.
    init(series: [String: [TimedValue]], start: Date, end: Date) {
        func inDay(_ id: String) -> [Double] {
            (series[id] ?? []).filter { $0.date >= start && $0.date < end }.map(\.value)
        }
        let temps = inDay("4097")
        tmax = temps.max()
        tmin = temps.min()
        gust = inDay("4191").max()
        let rainValues = inDay("4213")
        if !rainValues.isEmpty {
            let total = zip(rainValues, rainValues.dropFirst()).reduce(0) { $0 + Swift.max(0, $1.1 - $1.0) }
            rain = (total * 100).rounded() / 100
        }
    }

    /// Memberwise initializer.
    init(tmax: Double? = nil, tmin: Double? = nil, gust: Double? = nil, rain: Double? = nil) {
        self.tmax = tmax
        self.tmin = tmin
        self.gust = gust
        self.rain = rain
    }
}

/// The station's records, computed from day summaries.
struct StationRecords: Equatable {
    /// A record value and the "yyyy-MM-dd" day it was set.
    struct Entry: Equatable {
        /// The value, raw unit.
        let value: Double
        /// The day it was set.
        let day: String
    }

    /// Highest temperature.
    var high: Entry?
    /// Lowest temperature.
    var low: Entry?
    /// Top gust.
    var gust: Entry?
    /// Wettest day (rainless days ignored).
    var wettest: Entry?
    /// Earliest day with any data.
    var since: String?
    /// Days with any data.
    var dayCount: Int
    /// Heating degree days so far this month, °C·days.
    var monthHeating: Double
    /// Cooling degree days so far this month, °C·days.
    var monthCooling: Double

    /// The records across `days`, with month-to-date degree days for `today`'s month.
    ///
    /// - Parameters:
    ///   - days: Summaries keyed "yyyy-MM-dd".
    ///   - today: Today's key.
    init(days: [String: DayRecord], today: String) {
        high = nil; low = nil; gust = nil; wettest = nil
        monthHeating = 0; monthCooling = 0
        let dated = days.filter { !$0.value.isEmpty }.sorted { $0.key < $1.key }
        for (day, s) in dated {
            if let v = s.tmax, high.map({ v > $0.value }) ?? true { high = Entry(value: v, day: day) }
            if let v = s.tmin, low.map({ v < $0.value }) ?? true { low = Entry(value: v, day: day) }
            if let v = s.gust, gust.map({ v > $0.value }) ?? true { gust = Entry(value: v, day: day) }
            if let v = s.rain, v > 0, wettest.map({ v > $0.value }) ?? true { wettest = Entry(value: v, day: day) }
            if day.prefix(8) == today.prefix(8), day <= today, let lo = s.tmin, let hi = s.tmax {
                let dd = DerivedValues.degreeDays(minC: lo, maxC: hi)
                monthHeating += dd.heating
                monthCooling += dd.cooling
            }
        }
        since = dated.first?.key
        dayCount = dated.count
    }
}

/// Persists one summary per complete local day, so the Records card can
/// reach back further than SenseCAP's ~3-month window. Each refresh fills in
/// at most `backfillDaysPerRefresh` missing days (newest first, one
/// all-measurements request each); a stored day is never re-fetched. Stored
/// as JSON in Application Support, one file per device. A port of
/// apache/cgi-bin/_records.py.
actor RecordsStore {
    /// How far back SenseCAP keeps raw readings, days.
    static let historyDays = 90

    /// Missing days fetched per refresh.
    static let backfillDaysPerRefresh = 3

    /// The file this store reads and writes.
    private let fileURL: URL
    /// The calendar whose time zone defines a "local day".
    private let calendar: Calendar
    /// Loaded day summaries, keyed "yyyy-MM-dd".
    private var days: [String: DayRecord]?

    /// - Parameters:
    ///   - deviceEUI: The station; only letters and digits are used in the file name.
    ///   - directory: Where to keep the file (defaults to Application Support).
    ///   - calendar: Defines local days.
    init(deviceEUI: String, directory: URL? = nil, calendar: Calendar = .current) {
        let safe = deviceEUI.filter { $0.isLetter || $0.isNumber }
        let base = directory ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        fileURL = base.appendingPathComponent("records-\(safe.isEmpty ? "unknown" : safe).json")
        self.calendar = calendar
    }

    /// "yyyy-MM-dd" for a date, in `calendar`'s time zone.
    nonisolated func dayKey(_ date: Date) -> String {
        let c = calendar.dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", c.year ?? 0, c.month ?? 0, c.day ?? 0)
    }

    /// The stored days, loading the file on first use (empty if missing/corrupt).
    func storedDays() -> [String: DayRecord] {
        if let days { return days }
        let loaded = (try? Data(contentsOf: fileURL)).flatMap { try? JSONDecoder().decode([String: DayRecord].self, from: $0) }
        days = loaded ?? [:]
        return days ?? [:]
    }

    /// Writes the days atomically; failures are ignored (records are a nicety).
    private func save() {
        guard let days, let data = try? JSONEncoder().encode(days) else { return }
        try? FileManager.default.createDirectory(at: fileURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? data.write(to: fileURL, options: .atomic)
    }

    /// The complete days still to fetch, newest first: yesterday back
    /// `historyDays`, minus those stored.
    func missingDays(now: Date) -> [Date] {
        let stored = storedDays()
        let today = calendar.startOfDay(for: now)
        return (1...Self.historyDays).compactMap { calendar.date(byAdding: .day, value: -$0, to: today) }
            .filter { stored[dayKey($0)] == nil }
    }

    /// Fetches up to `backfillDaysPerRefresh` missing days and computes the
    /// records, counting today's running summary.
    ///
    /// - Parameters:
    ///   - client: Fetches a day's readings.
    ///   - todaySeries: The last 24 hours' readings (today is summarized from them).
    ///   - now: The current time.
    /// - Returns: The records.
    func refresh(client: SenseCAPClient, todaySeries: [String: [TimedValue]], now: Date = Date()) async -> StationRecords {
        var added = false
        for day in missingDays(now: now).prefix(Self.backfillDaysPerRefresh) {
            guard let end = calendar.date(byAdding: .day, value: 1, to: day),
                  let series = try? await client.fetchSeries(start: day, end: end) else { break }
            var current = storedDays()
            current[dayKey(day)] = DayRecord(series: series, start: day, end: end)
            days = current
            added = true
        }
        if added { save() }
        return records(todaySeries: todaySeries, now: now)
    }

    /// The records from stored days plus today's running summary, without fetching.
    func records(todaySeries: [String: [TimedValue]], now: Date = Date()) -> StationRecords {
        var merged = storedDays()
        let start = calendar.startOfDay(for: now)
        let today = DayRecord(series: todaySeries, start: start, end: now.addingTimeInterval(1))
        if !today.isEmpty { merged[dayKey(now)] = today }
        return StationRecords(days: merged, today: dayKey(now))
    }
}
