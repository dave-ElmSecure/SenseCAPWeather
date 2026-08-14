import Foundation

/// The weather station's own registered position on SenseCAP (Device
/// Management API's view_devices — see SenseCAPClient.fetchDeviceInfo()).
/// This is the single source of truth for "where is the station," used for
/// the Air Quality tile — SenseCAP has no air-quality sensor, so that data
/// comes from a location-based service (Open-Meteo) instead, and needs a
/// location to ask for. Mirrors apache/cgi-bin/_device_position.py.
struct DevicePosition {
    let latitude: Double
    let longitude: Double
}

/// Position plus display name, both fields on the same view_devices record
/// — SenseCAPClient.fetchDeviceInfo() fetches them together in one call
/// rather than two, mirroring how _device_position.py's get_device_position()
/// and get_device_name() share one fetch+cache. `name` is nil when SenseCAP
/// has none on file, same as the Apache side's None.
struct DeviceInfo {
    let position: DevicePosition
    let name: String?
}
