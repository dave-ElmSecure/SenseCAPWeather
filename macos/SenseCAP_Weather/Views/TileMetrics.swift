import SwiftUI

/// Shared sizing so every tile/card in a given grid is the same size
/// regardless of content — some have an extra badge (UV Index, Air
/// Quality, a forecast day's AQI figure) or sub-line (Wind Direction's
/// compass label, Air Quality's PM2.5) that others don't, so left to their
/// own intrinsic size they'd naturally come out shorter or taller. Each
/// height below is a floor (`minHeight`, top-aligned, with a trailing
/// `Spacer` absorbing the extra space in shorter tiles) rather than a hard
/// clip, so Dynamic Type can still grow tiles beyond it together,
/// uniformly, rather than being cut off.
enum TileMetrics {
    /// TileView/AirQualityTileView (the dashboard grid).
    /// 200pt fits the Air Temperature tile with all three secondary lines
    /// (24-hour low/high, 3-hour trend, feels-like).
    static let height: CGFloat = 200
    /// ForecastView's daily forecast cards.
    static let forecastDayCardHeight: CGFloat = 190
    /// ForecastView's hourly forecast cards.
    static let forecastHourCardHeight: CGFloat = 140
}
