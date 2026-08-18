import CoreLocation
import Foundation

/// One-shot device location, used only by LocalForecastView (the phone/Mac's
/// own live position, unlike ForecastView's station-registered one — see
/// ios/README.md's "Local forecast"). Not a continuous location stream: a
/// forecast doesn't need live tracking, just "where are we right now" on
/// each refresh, so this requests a single fix per call rather than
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
                return "Location access is denied. Enable it for this app in Settings to see the local forecast."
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
        guard isAuthorized else {
            throw LocationError.denied
        }

        return try await withCheckedThrowingContinuation { continuation in
            self.continuation = continuation
            manager.requestLocation()
        }
    }

    // CLAuthorizationStatus.authorizedWhenInUse doesn't exist on macOS —
    // there's no foreground/background distinction there the way there is
    // on iOS, so a granted request always lands on .authorizedAlways.
    private var isAuthorized: Bool {
        #if os(macOS)
        return authorizationStatus == .authorizedAlways
        #else
        return authorizationStatus == .authorizedWhenInUse || authorizationStatus == .authorizedAlways
        #endif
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
