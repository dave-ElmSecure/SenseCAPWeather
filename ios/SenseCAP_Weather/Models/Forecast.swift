import Foundation

/// shortForecast keyword -> icon key — mirrors _ICON_KEYWORDS/_condition_icon()
/// in apache/cgi-bin/_forecast.py, mapped onto SF Symbols instead of the web
/// version's hand-drawn SVGs (same approach as MeasurementInfo/_measurements.py).
enum WeatherIconKey {
    case storm, snow, rain, fog, cloud, cloudMoon, cloudSun, sun, moon

    /// SF Symbol name rendered for this icon key.
    var systemImage: String {
        switch self {
        case .storm: return "cloud.bolt.rain.fill"
        case .snow: return "cloud.snow.fill"
        case .rain: return "cloud.rain.fill"
        case .fog: return "cloud.fog.fill"
        case .cloud: return "cloud.fill"
        case .cloudMoon: return "cloud.moon.fill"
        case .cloudSun: return "cloud.sun.fill"
        case .sun: return "sun.max.fill"
        case .moon: return "moon.stars.fill"
        }
    }

    /// Checked in order; first keyword match wins — same order/logic as
    /// _ICON_KEYWORDS/_condition_icon() in _forecast.py.
    ///
    /// - Parameters:
    ///   - shortForecast: NWS's free-text summary for a forecast period
    ///     (e.g. "Chance Showers And Thunderstorms").
    ///   - isDaytime: Whether this period is a daytime period, per NWS's own
    ///     `isDaytime` flag; used to pick between the day and night variant
    ///     of an icon when the condition text itself doesn't disambiguate.
    /// - Returns: The matching `WeatherIconKey`.
    static func forCondition(_ shortForecast: String, isDaytime: Bool) -> WeatherIconKey {
        let text = shortForecast.lowercased()
        func matches(_ keywords: [String]) -> Bool { keywords.contains { text.contains($0) } }

        if matches(["thunderstorm", "tstorm"]) { return .storm }
        if matches(["snow", "sleet", "flurries", "blizzard", "ice"]) { return .snow }
        if matches(["rain", "showers", "drizzle"]) { return .rain }
        if matches(["fog", "haze", "mist", "smoke"]) { return .fog }
        if text.contains("cloudy") || text.contains("overcast") { return isDaytime ? .cloud : .cloudMoon }
        if text.contains("partly") || text.contains("mostly sunny") || text.contains("mostly clear") {
            return isDaytime ? .cloudSun : .cloudMoon
        }
        return isDaytime ? .sun : .moon
    }

    /// WMO weather-code -> icon key, for Open-Meteo's forecast API
    /// (OpenMeteoForecastClient, NWSClient's fallback for locations outside
    /// NWS's US-only coverage — see NWSClient's doc comment). Open-Meteo has
    /// no free-text shortForecast the way NWS does, just this numeric
    /// vocabulary (https://open-meteo.com/en/docs's "WMO Weather interpretation
    /// codes" table), so this is a parallel mapping to forCondition(_:isDaytime:)
    /// above rather than a reuse of it.
    ///
    /// - Parameters:
    ///   - code: The WMO weather interpretation code reported by Open-Meteo.
    ///   - isDaytime: Whether this period is daytime; used to pick between
    ///     the day and night variant of an icon for clear/partly-cloudy codes.
    /// - Returns: The matching `WeatherIconKey`.
    static func forWMOCode(_ code: Int, isDaytime: Bool) -> WeatherIconKey {
        switch code {
        case 95, 96, 99: return .storm
        case 71, 73, 75, 77, 85, 86: return .snow
        case 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82: return .rain
        case 45, 48: return .fog
        case 3: return isDaytime ? .cloud : .cloudMoon
        case 2: return isDaytime ? .cloudSun : .cloudMoon
        default: return isDaytime ? .sun : .moon // 0 (clear), 1 (mainly clear), and any unrecognized code
        }
    }
}

/// Converts a forecast's temperature/wind values (always °F/mph — see
/// HourlyForecastPeriod/DailyForecastPeriod below) to the caller's chosen
/// display units at render time, mirroring apache/cgi-bin/_forecast.py's
/// `_convert_forecast_temperature()`/`_convert_wind_text()`. Kept as a
/// standalone, testable type (rather than private helpers inside
/// ForecastCards.swift) the same way ReadingFormatter/UnitConversion are —
/// see UnitConversion.swift.
///
/// Conversion happens here, at render time, rather than baked into
/// HourlyForecastPeriod/DailyForecastPeriod at fetch time the way
/// apache/'s Python does it — so changing a unit preference while a
/// forecast screen is already showing updates it immediately, with no
/// re-fetch, the same reasoning as TileView/HistoryChartView's own
/// render-time conversion.
enum ForecastUnitConversion {
    /// Converts one forecast temperature to the caller's chosen TemperatureUnit.
    ///
    /// Both NWSClient and OpenMeteoForecastClient always report °F (see
    /// HourlyForecastPeriod/DailyForecastPeriod's `unit` doc comments
    /// below), so `nwsUnit` is really only ever "F" in practice — the "C"
    /// branch exists defensively, mirroring how _forecast.py's own
    /// converter handles NWS's technically-either-unit schema.
    ///
    /// - Parameters:
    ///   - value: Raw temperature in `nwsUnit`, or nil.
    ///   - nwsUnit: The period's own unit letter ("F" or "C").
    ///   - unit: The caller's chosen TemperatureUnit.
    /// - Returns: The converted value, rounded to the nearest whole degree
    ///   (matching NWS's own no-decimal style), or nil if `value` is nil.
    static func convertTemperature(_ value: Int?, from nwsUnit: String, to unit: TemperatureUnit) -> Int? {
        guard let value else { return nil }
        let celsius = nwsUnit.uppercased() == "C" ? Double(value) : UnitConversion.fahrenheitToCelsius(Double(value))
        return Int(unit.convert(celsius: celsius).rounded())
    }

    /// Converts an NWS/Open-Meteo wind-speed/gust text string to the
    /// caller's chosen SpeedUnit, preserving its "X mph"/"X to Y mph"
    /// shape.
    ///
    /// Both clients always report mph as free text — not a clean number
    /// the way SenseCAP's own wind readings are — so this regex-matches
    /// each number, converts it via `UnitConversion.mphToMps` +
    /// `SpeedUnit.convert(metersPerSecond:)`, and rebuilds the same shape
    /// with the new numbers/unit suffix.
    ///
    /// - Parameters:
    ///   - text: NWS/Open-Meteo's own wind-speed/gust text (e.g. "10 mph"), or nil.
    ///   - unit: The caller's chosen SpeedUnit.
    /// - Returns: The converted text, or `text` unchanged if it's nil or
    ///   `unit` is `.mph` — already what's reported, so converting
    ///   mph -> m/s -> mph would just be a lossy round-trip of numbers
    ///   that were already correct.
    static func convertWindText(_ text: String?, to unit: SpeedUnit) -> String? {
        guard let text, unit != .mph else { return text }
        let numberPattern = /\d+(?:\.\d+)?/
        let convertedNumbers = text.replacing(numberPattern) { match in
            guard let mph = Double(match.output) else { return String(match.output) }
            let converted = unit.convert(metersPerSecond: UnitConversion.mphToMps(mph))
            return String(Int(converted.rounded()))
        }
        return convertedNumbers.replacing(/(?i)mph/, with: unit.symbol)
    }
}

/// One hourly forecast period from the National Weather Service — mirrors
/// get_hourly_forecast() in apache/cgi-bin/_forecast.py.
struct HourlyForecastPeriod: Identifiable {
    /// Synthetic identity — forecast periods have no natural unique key of
    /// their own from the app's point of view, so a fresh UUID is used.
    let id = UUID()
    /// Start time of this hourly period.
    let time: Date
    /// Forecast temperature for this period, or nil if NWS didn't report one.
    let temperature: Int?
    /// Temperature unit ("F" or "C") for `temperature`.
    let unit: String
    /// Icon to display for this period's conditions.
    let iconKey: WeatherIconKey
    /// NWS's free-text condition summary (e.g. "Sunny").
    let shortForecast: String
    /// Probability of precipitation, percent, or nil if not reported.
    let pop: Int?
    /// Sustained wind speed, as free text (e.g. "10 mph" or "10 to 15 mph"),
    /// or nil if not reported.
    let windSpeed: String?
    /// Wind direction as a 16-point compass label (e.g. "NW"), or nil if not reported.
    let windDirection: String?
    /// Peak wind gust, as free text (e.g. "20 mph"), or nil if NWS didn't
    /// report a gust for this period (typically: gusts weren't notably
    /// higher than the sustained speed above).
    let windGust: String?
}

/// One daily forecast entry — one calendar day, pairing NWS's day/night
/// periods — mirrors get_daily_forecast() in apache/cgi-bin/_forecast.py.
struct DailyForecastPeriod: Identifiable {
    /// Synthetic identity — forecast periods have no natural unique key of
    /// their own from the app's point of view, so a fresh UUID is used.
    let id = UUID()
    /// The calendar date this entry represents.
    let date: Date
    /// Forecast high temperature, or nil if the day-period wasn't reported.
    let high: Int?
    /// Forecast low temperature, or nil if the night-period wasn't reported.
    let low: Int?
    /// Temperature unit ("F" or "C") for `high`/`low`.
    let unit: String
    /// Icon to display for this day's conditions.
    let iconKey: WeatherIconKey
    /// NWS's free-text condition summary (e.g. "Sunny").
    let shortForecast: String
    /// Sustained wind speed, as free text (e.g. "10 mph" or "10 to 15 mph"),
    /// or nil if not reported.
    let windSpeed: String?
    /// Wind direction as a 16-point compass label (e.g. "NW"), or nil if not reported.
    let windDirection: String?
    /// Peak wind gust, as free text (e.g. "20 mph"), or nil if NWS didn't
    /// report a gust for this period (typically: gusts weren't notably
    /// higher than the sustained speed above).
    let windGust: String?
}
