import Foundation

/// The user's own dashboard tile order, set on Settings → Tile Order and
/// remembered across launches (in UserDefaults, via `@AppStorage`, under
/// `storageKey`).
///
/// Stored as a list of tile IDs — a SenseCAP measurement_id, or
/// `airQualityTileID` for the Air Quality tile. Tiles are shown in that
/// list's order; any tile missing from it (nothing saved yet, after
/// "Reset to Default Order", or a measurement the station only started
/// reporting since the order was saved) goes after every listed one, in
/// the app's default order (`MeasurementInfo.sortKey`, Air Quality last).
/// IDs saved for tiles that aren't on the dashboard right now (e.g. Air
/// Quality while Open-Meteo is unreachable) stay saved, so that tile
/// returns to its chosen place when it comes back.
///
/// The stored form is the IDs joined by commas (`""` = no custom order) —
/// a plain String so `@AppStorage` can hold it directly. Neither
/// measurement_ids nor `airQualityTileID` ever contain a comma.
enum TileOrder {
    /// UserDefaults key the custom order is saved under. Read/written via
    /// `@AppStorage(TileOrder.storageKey)` in DashboardView and
    /// TileOrderSettingsView.
    static let storageKey = "tileOrder"

    /// The Air Quality tile's ID in the saved order — not a SenseCAP
    /// measurement, so it needs a fixed sentinel. Matches the
    /// "air_quality" key DashboardView already uses for its chart sheet.
    static let airQualityTileID = "air_quality"

    /// UserDefaults key for the tiles the user has switched off on Settings →
    /// Tile Order — the same comma-joined form as `storageKey` (see
    /// `decode(_:)`/`encode(_:)`); "" = every tile shown. Hidden tiles keep
    /// their place in the order, so switching one back on puts it where it
    /// was.
    static let hiddenStorageKey = "hiddenTiles"

    /// The hidden-tiles list after switching one tile on or off.
    ///
    /// - Parameters:
    ///   - id: The tile's ID.
    ///   - hidden: true to hide it, false to show it.
    ///   - current: The decoded hidden list before the change.
    /// - Returns: `current` with `id` added (once) or removed.
    static func settingHidden(_ id: String, hidden: Bool, in current: [String]) -> [String] {
        let others = current.filter { $0 != id }
        return hidden ? others + [id] : others
    }

    /// Parses the stored form into tile IDs.
    ///
    /// - Parameter stored: The `@AppStorage` string; any value, `""` included.
    /// - Returns: The saved IDs in order, with empty entries dropped (so
    ///   `""` gives `[]`, i.e. no custom order).
    static func decode(_ stored: String) -> [String] {
        stored.split(separator: ",").map(String.init).filter { !$0.isEmpty }
    }

    /// Builds the stored form from tile IDs.
    ///
    /// - Parameter ids: Tile IDs in the order to save; none may contain a comma.
    /// - Returns: The IDs joined by commas (`""` for an empty list).
    static func encode(_ ids: [String]) -> String {
        ids.joined(separator: ",")
    }

    /// The app's built-in placement for a tile, used when no custom order
    /// covers it.
    ///
    /// - Parameter id: A measurement_id or `airQualityTileID`.
    /// - Returns: `MeasurementInfo.sortKey(id)` for a measurement; for Air
    ///   Quality, a key after every measurement's (it has always been the
    ///   last tile).
    static func defaultSortKey(_ id: String) -> (Int, String) {
        id == airQualityTileID ? (Int.max, id) : MeasurementInfo.sortKey(id)
    }

    /// Puts tile IDs into display order.
    ///
    /// - Parameters:
    ///   - ids: The tiles currently on the dashboard, in any order.
    ///   - saved: The decoded custom order (`[]` for none).
    /// - Returns: `ids` sorted by their position in `saved`; IDs not in
    ///   `saved` come after all of those, by `defaultSortKey`.
    static func ordered(_ ids: [String], saved: [String]) -> [String] {
        ids.sorted { a, b in
            let savedA = saved.firstIndex(of: a) ?? Int.max
            let savedB = saved.firstIndex(of: b) ?? Int.max
            if savedA != savedB { return savedA < savedB }
            return defaultSortKey(a) < defaultSortKey(b)
        }
    }

    /// The order to save after the user rearranges the tiles on screen.
    ///
    /// - Parameters:
    ///   - displayed: The on-screen tiles' IDs, in their new order.
    ///   - previouslySaved: The decoded order saved before this change.
    /// - Returns: `displayed`, followed by any previously saved IDs that
    ///   aren't on screen now (kept, in their saved order, so a tile that's
    ///   temporarily missing keeps its place).
    static func saving(displayed: [String], previouslySaved: [String]) -> [String] {
        displayed + previouslySaved.filter { !displayed.contains($0) }
    }
}

/// One row of Settings → Tile Order: a dashboard tile's ID, title, and
/// icon, as shown on the tile itself.
struct TileOrderItem: Identifiable, Equatable {
    /// The tile's ID — a measurement_id, or `TileOrder.airQualityTileID`.
    let id: String
    /// The tile's title, e.g. "Air Temperature".
    let label: String
    /// SF Symbol name of the tile's icon.
    let systemImage: String
}
