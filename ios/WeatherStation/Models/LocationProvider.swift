import CoreLocation
import Foundation

/// One-shot device location, used only for the Air Quality tile (Open-Meteo
/// has no per-device data — see ios/README.md). Not a continuous location
/// stream: air quality doesn't need live tracking, just "where are we right
/// now" on each refresh, so this requests a single fix per call rather than
/// subscribing to updates.
@MainActor
@Observable
final class LocationProvider: NSObject, CLLocationManagerDelegate {
    enum LocationError: LocalizedError {
        case denied
        case unavailable

        var errorDescription: String? {
            switch self {
            case .denied:
                return "Location access is denied. Enable it in Settings to see Air Quality."
            case .unavailable:
                return "Could not determine the current location."
            }
        }
    }

    private let manager = CLLocationManager()
    private var continuation: CheckedContinuation<CLLocationCoordinate2D, Error>?

    private(set) var authorizationStatus: CLAuthorizationStatus

    override init() {
        authorizationStatus = manager.authorizationStatus
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyKilometer
    }

    func currentCoordinate() async throws -> CLLocationCoordinate2D {
        if authorizationStatus == .notDetermined {
            manager.requestWhenInUseAuthorization()
            for _ in 0..<50 { // wait up to ~5s for the system prompt to be answered
                if authorizationStatus != .notDetermined { break }
                try await Task.sleep(nanoseconds: 100_000_000)
            }
        }
        guard authorizationStatus == .authorizedWhenInUse || authorizationStatus == .authorizedAlways else {
            throw LocationError.denied
        }

        return try await withCheckedThrowingContinuation { continuation in
            self.continuation = continuation
            manager.requestLocation()
        }
    }

    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        let status = manager.authorizationStatus
        Task { @MainActor in
            self.authorizationStatus = status
        }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let coordinate = locations.last?.coordinate else { return }
        Task { @MainActor in
            self.continuation?.resume(returning: coordinate)
            self.continuation = nil
        }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        Task { @MainActor in
            self.continuation?.resume(throwing: error)
            self.continuation = nil
        }
    }
}
