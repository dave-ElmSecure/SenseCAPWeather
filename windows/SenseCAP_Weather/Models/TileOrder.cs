using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Models;

/// <summary>
/// The user's own dashboard tile order, set in Settings → Tile Order and
/// remembered across launches (in settings.json, as
/// <see cref="AppSettings.TileOrderStorage"/>). A line-for-line port of
/// macos/'s <c>TileOrder.swift</c>.
///
/// Stored as a list of tile IDs — a SenseCAP measurement_id, or
/// <see cref="AirQualityTileID"/> for the Air Quality tile. Tiles are shown in
/// that list's order; any tile missing from it (nothing saved yet, after
/// "Reset to Default Order", or a measurement the station only started
/// reporting since) goes after every listed one, in the app's default order
/// (<see cref="MeasurementInfo.SortKey"/>, Air Quality last). IDs saved for
/// tiles not on the dashboard right now stay saved, so such a tile returns to
/// its chosen place when it comes back. The stored form is the IDs joined by
/// commas ("" = no custom order); no ID ever contains a comma.
/// </summary>
public static class TileOrder
{
    /// <summary>The Air Quality tile's ID in the saved order — not a SenseCAP measurement, so it needs a fixed sentinel.</summary>
    public const string AirQualityTileID = "air_quality";

    /// <summary>Parses the stored form into tile IDs.</summary>
    /// <param name="stored">The stored string; any value, null or "" included.</param>
    /// <returns>The saved IDs in order, empty entries dropped (so "" gives an empty list, i.e. no custom order).</returns>
    public static List<string> Decode(string? stored) =>
        (stored ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries).ToList();

    /// <summary>Builds the stored form from tile IDs.</summary>
    /// <param name="ids">Tile IDs in the order to save; none may contain a comma.</param>
    /// <returns>The IDs joined by commas ("" for an empty list).</returns>
    public static string Encode(IEnumerable<string> ids) => string.Join(",", ids);

    /// <summary>The app's built-in placement for a tile, used when no custom order covers it.</summary>
    /// <param name="id">A measurement_id or <see cref="AirQualityTileID"/>.</param>
    /// <returns><see cref="MeasurementInfo.SortKey"/> for a measurement; for Air Quality, a key after every measurement's (it has always been the last tile).</returns>
    public static (int Rank, string ID) DefaultSortKey(string id) =>
        id == AirQualityTileID ? (int.MaxValue, id) : MeasurementInfo.SortKey(id);

    /// <summary>Puts tile IDs into display order.</summary>
    /// <param name="ids">The tiles currently on the dashboard, in any order.</param>
    /// <param name="saved">The decoded custom order (empty for none).</param>
    /// <returns><paramref name="ids"/> sorted by their position in <paramref name="saved"/>; IDs not in it come after all of those, by <see cref="DefaultSortKey"/>.</returns>
    public static List<string> Ordered(IEnumerable<string> ids, IReadOnlyList<string> saved)
    {
        int SavedIndex(string id)
        {
            var index = saved.ToList().IndexOf(id);
            return index < 0 ? int.MaxValue : index;
        }
        return ids
            .OrderBy(SavedIndex)
            .ThenBy(id => DefaultSortKey(id).Rank)
            .ThenBy(id => DefaultSortKey(id).ID, StringComparer.Ordinal)
            .ToList();
    }

    /// <summary>The order to save after the user rearranges the tiles on screen.</summary>
    /// <param name="displayed">The on-screen tiles' IDs, in their new order.</param>
    /// <param name="previouslySaved">The decoded order saved before this change.</param>
    /// <returns><paramref name="displayed"/>, followed by any previously saved IDs that aren't on screen now (kept, in their saved order, so a temporarily missing tile keeps its place).</returns>
    public static List<string> Saving(IReadOnlyList<string> displayed, IEnumerable<string> previouslySaved) =>
        displayed.Concat(previouslySaved.Where(id => !displayed.Contains(id))).ToList();

    /// <summary>The hidden-tiles list (<see cref="AppSettings.HiddenTilesStorage"/>, decoded) after switching one tile on or off. Hidden tiles keep their place in the order, so showing one again puts it back where it was.</summary>
    /// <param name="id">The tile's ID.</param>
    /// <param name="hidden">true to hide it, false to show it.</param>
    /// <param name="current">The decoded hidden list before the change.</param>
    /// <returns><paramref name="current"/> with <paramref name="id"/> added (once) or removed.</returns>
    public static List<string> SettingHidden(string id, bool hidden, IEnumerable<string> current)
    {
        var others = current.Where(other => other != id).ToList();
        if (hidden)
        {
            others.Add(id);
        }
        return others;
    }
}

/// <summary>One row of Settings → Tile Order: a dashboard tile's ID, title, and icon, as shown on the tile itself.</summary>
/// <param name="ID">The tile's ID — a measurement_id, or <see cref="TileOrder.AirQualityTileID"/>.</param>
/// <param name="Label">The tile's title, e.g. "Temperature".</param>
/// <param name="Icon">The tile's emoji icon.</param>
/// <param name="Hidden">Whether the tile is switched off on the dashboard.</param>
public sealed record TileOrderItem(string ID, string Label, string Icon, bool Hidden = false)
{
    /// <summary>The row's text in the Settings list: icon, two spaces, title, and "(hidden)" for a hidden tile.</summary>
    public override string ToString() => Hidden ? $"{Icon}  {Label}  {Loc.T("(hidden)")}" : $"{Icon}  {Label}";
}
