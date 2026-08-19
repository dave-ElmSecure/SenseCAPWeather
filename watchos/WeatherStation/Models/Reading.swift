import Foundation

/// A single "latest telemetry" reading, ready to display on a row. Mirrors
/// ios/'s Reading — trimmed of HistoryPoint/HistoryRange, since this app has
/// no history-chart screen (a 41mm/45mm face has no good place to put one;
/// see watchos/README.md).
struct Reading: Identifiable {
    /// Uses the measurement ID itself as the stable identity for `ForEach`,
    /// since a device reports at most one current value per measurement.
    var id: String { measurementID }
    /// SenseCAP measurement_id string (e.g. "4097" for Air Temperature).
    let measurementID: String
    /// Human-readable label for this measurement (e.g. "Air Temperature").
    let label: String
    /// SenseCAP's own unit string for the raw `value` (e.g. "°C").
    let unit: String
    /// The raw measurement value, in SenseCAP's own unit.
    let value: Double
    /// Pre-formatted display string (unit-converted/labeled per
    /// ReadingFormatter), ready to show directly on a row.
    let display: String
    /// When this reading was taken.
    let time: Date
}
