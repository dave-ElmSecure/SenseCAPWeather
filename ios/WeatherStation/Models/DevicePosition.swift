import Foundation

/// The weather station's own registered position on SenseCAP (Device
/// Management API's view_devices — see SenseCAPClient.fetchDevicePosition()).
/// This is the single source of truth for "where is the station," used for
/// the Air Quality tile — SenseCAP has no air-quality sensor, so that data
/// comes from a location-based service (Open-Meteo) instead, and needs a
/// location to ask for. Mirrors apache/cgi-bin/_device_position.py.
struct DevicePosition {
    let latitude: Double
    let longitude: Double
}
