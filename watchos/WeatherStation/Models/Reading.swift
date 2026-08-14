import Foundation

/// A single "latest telemetry" reading, ready to display on a row. Mirrors
/// ios/'s Reading — trimmed of HistoryPoint/HistoryRange, since this app has
/// no history-chart screen (a 41mm/45mm face has no good place to put one;
/// see watchos/README.md).
struct Reading: Identifiable {
    var id: String { measurementID }
    let measurementID: String
    let label: String
    let unit: String
    let value: Double
    let display: String
    let time: Date
}
