import Foundation

/// One timestamped reading in SenseCAP's raw unit — the shape the wind rose
/// and records code work from (see `SenseCAPClient.parseSeries(from:)`).
struct TimedValue: Equatable {
    /// When the reading was taken.
    let date: Date
    /// The reading, raw unit.
    let value: Double
}

/// How often the wind blew from each direction, and how hard, over the last
/// 24 hours, 7 days or 30 days — the Wind Rose card. Bins paired Wind Direction (4104) and Wind
/// Speed (4105) readings into `sectorCount` sectors and `speedBandsMPS`
/// bands. A port of apache/cgi-bin/_wind_rose.py's binning.
struct WindRose: Equatable {
    /// Compass sectors: 16 of 22.5°, sector 0 centred on north.
    static let sectorCount = 16

    /// Compass-point names of the sectors, clockwise from north.
    static let sectorNames = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                              "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]

    /// Below this speed, m/s, a reading is calm (no meaningful direction).
    static let calmMPS = 0.5

    /// Lower edges of the speed bands, m/s: 0.5–2, 2–4, 4–6, 6–8, ≥ 8.
    static let speedBandsMPS = [0.5, 2.0, 4.0, 6.0, 8.0]

    /// SenseCAP measurement_id of Wind Direction, degrees.
    static let directionID = "4104"

    /// SenseCAP measurement_id of Wind Speed, m/s.
    static let speedID = "4105"

    /// Records to request per measurement for a range's rose. A station
    /// reports about every 5 minutes, so 30 days is ~8,640 readings at an exact 5 minutes (this station sends ~8,700) — more
    /// than `HistoryRange.month.limit` (6,000, sized for charts), which
    /// would silently cut the rose to ~21 days. Matches
    /// apache/cgi-bin/_wind_rose.py's RANGES.
    ///
    /// - Parameter range: The rose's lookback window.
    /// - Returns: 600 for 24 hours, 3,000 for 7 days, 12,000 for 30 days.
    static func limit(for range: HistoryRange) -> Int {
        switch range {
        case .day: return 600
        case .week: return 3000
        case .month: return 12000
        }
    }

    /// Largest gap between a direction and a speed reading for them to pair, seconds.
    static let pairToleranceSeconds: TimeInterval = 60

    /// Counts per sector (outer, `sectorCount`) per speed band (inner).
    var sectors: [[Int]]
    /// Readings below `calmMPS`.
    var calm: Int
    /// All paired readings, calm included.
    var total: Int

    /// An empty rose.
    static let empty = WindRose(sectors: Array(repeating: Array(repeating: 0, count: speedBandsMPS.count),
                                               count: sectorCount), calm: 0, total: 0)

    /// Pairs each speed with the nearest direction reading (within
    /// `pairToleranceSeconds`) and bins the pairs.
    ///
    /// - Parameters:
    ///   - directions: Wind Direction readings, ascending by date.
    ///   - speeds: Wind Speed readings, ascending by date.
    init(directions: [TimedValue], speeds: [TimedValue]) {
        var pairs: [(direction: Double, speed: Double)] = []
        var i = 0
        for s in speeds {
            while i + 1 < directions.count,
                  abs(directions[i + 1].date.timeIntervalSince(s.date)) <= abs(directions[i].date.timeIntervalSince(s.date)) {
                i += 1
            }
            if !directions.isEmpty, abs(directions[i].date.timeIntervalSince(s.date)) <= Self.pairToleranceSeconds {
                pairs.append((directions[i].value, s.value))
            }
        }
        self.init(pairs: pairs)
    }

    /// Bins (direction °, speed m/s) pairs.
    init(pairs: [(direction: Double, speed: Double)]) {
        var rose = Self.empty
        let width = 360.0 / Double(Self.sectorCount)
        for pair in pairs {
            rose.total += 1
            guard pair.speed >= Self.calmMPS else {
                rose.calm += 1
                continue
            }
            var d = pair.direction.truncatingRemainder(dividingBy: 360)
            if d < 0 { d += 360 }
            let sector = Int((d + width / 2) / width) % Self.sectorCount
            let band = Self.speedBandsMPS.lastIndex { pair.speed >= $0 } ?? 0
            rose.sectors[sector][band] += 1
        }
        self = rose
    }

    /// Memberwise initializer.
    init(sectors: [[Int]], calm: Int, total: Int) {
        self.sectors = sectors
        self.calm = calm
        self.total = total
    }

    /// The sector the wind came from most often, or nil if all calm/empty.
    var prevailingSector: Int? {
        let totals = sectors.map { $0.reduce(0, +) }
        guard let peak = totals.max(), peak > 0 else { return nil }
        return totals.firstIndex(of: peak)
    }
}
