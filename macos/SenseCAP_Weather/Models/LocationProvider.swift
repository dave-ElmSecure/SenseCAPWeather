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
    /// Failure modes `currentCoordinate()` can throw.
    enum LocationError: LocalizedError {
        /// The user has denied (or not granted) location permission.
        case denied
        /// A location fix could not be obtained for some other reason.
        case unavailable

        var errorDescription: String? {
            switch self {
            case .denied:
                return String(localized: "Location access is denied. Enable it for this app in Settings to see the local forecast.")
            case .unavailable:
                return String(localized: "Could not determine the current location.")
            }
        }
    }

    /// The underlying Core Location manager driving authorization requests
    /// and one-shot location fixes.
    private let manager = CLLocationManager()
    /// Holds the in-flight continuation for `currentCoordinate()` between
    /// calling `manager.requestLocation()` and one of the
    /// `CLLocationManagerDelegate` callbacks resuming it below.
    private var continuation: CheckedContinuation<CLLocationCoordinate2D, Error>?

    /// The manager's current authorization status, mirrored here so SwiftUI
    /// views can observe it without holding a reference to `manager` itself.
    private(set) var authorizationStatus: CLAuthorizationStatus

    override init() {
        authorizationStatus = manager.authorizationStatus
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyKilometer
    }

    /// Requests (prompting for permission first if needed) a single current
    /// location fix.
    ///
    /// - Returns: The device's current coordinate.
    /// - Throws: `LocationError.denied` if permission is denied,
    ///   `LocationError.unavailable`/the underlying Core Location error if a
    ///   fix couldn't be obtained.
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
    /// Whether `authorizationStatus` currently permits requesting a location.
    private var isAuthorized: Bool {
        #if os(macOS)
        return authorizationStatus == .authorizedAlways
        #else
        return authorizationStatus == .authorizedWhenInUse || authorizationStatus == .authorizedAlways
        #endif
    }

    /// `CLLocationManagerDelegate` callback: mirrors the manager's updated
    /// authorization status onto `authorizationStatus`, hopping back to the
    /// main actor since this delegate method may be called off it.
    ///
    /// - Parameter manager: The location manager reporting the change.
    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        let status = manager.authorizationStatus
        Task { @MainActor in
            self.authorizationStatus = status
        }
    }

    /// `CLLocationManagerDelegate` callback: resumes the pending
    /// `currentCoordinate()` continuation with the newest reported location.
    ///
    /// - Parameters:
    ///   - manager: The location manager reporting the update.
    ///   - locations: The locations received; only the most recent is used.
    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let coordinate = locations.last?.coordinate else { return }
        Task { @MainActor in
            self.continuation?.resume(returning: coordinate)
            self.continuation = nil
        }
    }

    /// `CLLocationManagerDelegate` callback: resumes the pending
    /// `currentCoordinate()` continuation with the reported failure.
    ///
    /// - Parameters:
    ///   - manager: The location manager reporting the failure.
    ///   - error: The underlying Core Location error.
    nonisolated func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        Task { @MainActor in
            self.continuation?.resume(throwing: error)
            self.continuation = nil
        }
    }
}
