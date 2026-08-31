namespace SenseCAP_Weather.Models;

/// <summary>
/// The weather station's own registered position on SenseCAP (Device
/// Management API's view_devices — see Networking/SenseCAPClient.cs's
/// <c>FetchDeviceInfoAsync</c>). This is the single source of truth for
/// "where is the station," used for the Air Quality tile — SenseCAP has no
/// air-quality sensor, so that data comes from a location-based service
/// (Open-Meteo) instead, and needs a location to ask for. Mirrors
/// apache/cgi-bin/_device_position.py.
/// </summary>
/// <param name="Latitude">Station latitude, decimal degrees.</param>
/// <param name="Longitude">Station longitude, decimal degrees.</param>
public sealed record DevicePosition(double Latitude, double Longitude);

/// <summary>
/// Position plus display name, both fields on the same view_devices record
/// — <c>SenseCAPClient.FetchDeviceInfoAsync</c> fetches them together in one
/// call rather than two, mirroring how _device_position.py's
/// get_device_position() and get_device_name() share one fetch+cache.
/// <paramref name="Name"/> is null when SenseCAP has none on file, same as
/// the Apache side's None.
/// </summary>
/// <param name="Position">The station's registered latitude/longitude.</param>
/// <param name="Name">The station's display name on SenseCAP, or null if none is set.</param>
public sealed record DeviceInfo(DevicePosition Position, string? Name);
