import SwiftUI

/// Shared sizing for TileView/AirQualityTileView so every tile in the grid
/// is the same size regardless of content — some tiles have an extra badge
/// (UV Index, Air Quality) or sub-line (Wind Direction's compass label,
/// Air Quality's PM2.5) that others don't, so left to their own intrinsic
/// size they'd naturally come out shorter or taller. `height` is a floor
/// (`minHeight`, top-aligned, with a trailing `Spacer` absorbing the extra
/// space in shorter tiles) rather than a hard clip, so Dynamic Type can
/// still grow tiles beyond it together, uniformly, rather than being cut off.
enum TileMetrics {
    static let height: CGFloat = 186
}
