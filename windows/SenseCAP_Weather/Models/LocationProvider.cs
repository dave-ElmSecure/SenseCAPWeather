using Windows.Devices.Geolocation;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Models;

/// <summary>
/// Thrown by <see cref="LocationProvider.GetCurrentCoordinateAsync"/> on failure.
/// </summary>
public sealed class LocationException : Exception
{
    public LocationException(string message) : base(message)
    {
    }
}

/// <summary>
/// One-shot device location, used only by Views/LocalForecastView (this
/// PC's own live position, unlike ForecastView's station-registered one —
/// see ios/README.md's "Local forecast"). Not a continuous location stream:
/// a forecast doesn't need live tracking, just "where are we right now" on
/// each refresh, so this requests a single fix per call rather than
/// subscribing to updates. Wraps Windows.Devices.Geolocation.Geolocator —
/// the WinRT projection of the OS's own location service, the Windows
/// equivalent of Apple's CoreLocation (Models/LocationProvider.swift there).
/// </summary>
public sealed class LocationProvider
{
    /// <summary>
    /// Requests (prompting for permission first if needed) a single current
    /// location fix.
    /// </summary>
    /// <returns>The device's current coordinate.</returns>
    /// <exception cref="LocationException">If permission is denied, or a fix couldn't be obtained for any other reason.</exception>
    public async Task<(double Latitude, double Longitude)> GetCurrentCoordinateAsync()
    {
        GeolocationAccessStatus access;
        try
        {
            access = await Geolocator.RequestAccessAsync();
        }
        catch (Exception ex)
        {
            throw new LocationException(Loc.F("Could not determine the current location: {0}", ex.Message));
        }

        if (access != GeolocationAccessStatus.Allowed)
        {
            throw new LocationException(
                Loc.T("Location access is denied. Enable it in Windows Settings > Privacy & security > Location (and allow desktop apps) to see the local forecast."));
        }

        var geolocator = new Geolocator { DesiredAccuracy = PositionAccuracy.Default };
        try
        {
            var position = await geolocator.GetGeopositionAsync(
                maximumAge: TimeSpan.FromMinutes(5), timeout: TimeSpan.FromSeconds(15));
            var coordinate = position.Coordinate.Point.Position;
            return (coordinate.Latitude, coordinate.Longitude);
        }
        catch (Exception ex)
        {
            throw new LocationException(Loc.F("Could not determine the current location: {0}", ex.Message));
        }
    }
}
