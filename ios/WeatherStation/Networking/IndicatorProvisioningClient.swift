import Foundation

/// One SenseCAP Indicator discovered on the local network.
struct DiscoveredIndicator: Identifiable, Equatable {
    var id: String { name }
    /// The mDNS instance name — indicator/main/net/provisioning.c
    /// advertises this as "SenseCAP Indicator".
    let name: String
    let hostName: String
    let port: Int
}

/// Failure modes `IndicatorProvisioningClient.provision(_:to:)` can throw.
enum IndicatorProvisioningError: LocalizedError {
    /// The Indicator responded with a non-200 HTTP status.
    case http(Int)
    /// The request couldn't be completed at all (network-level failure).
    case network(Error)

    var errorDescription: String? {
        switch self {
        case .http(let code):
            return "The Indicator responded with HTTP \(code)."
        case .network(let error):
            return "Could not reach the Indicator: \(error.localizedDescription)"
        }
    }
}

/// Discovers SenseCAP Indicators advertising themselves on the local
/// network and pushes this app's already-saved credentials to one — the
/// same "already-onboarded phone hands credentials to a companion device"
/// role `WatchConnectivityManager` plays for the paired Apple Watch, just
/// over local Wi-Fi/mDNS instead of WatchConnectivity (see
/// indicator/README.md's "Credential provisioning" for the full design,
/// and indicator/main/net/provisioning.c for the device-side counterpart
/// to this file). Nothing about this reaches SenseCAP itself — it's
/// purely local-network device pairing.
///
/// Uses Foundation's `NetServiceBrowser`/`NetService` (classic Bonjour)
/// rather than the Network framework — the simpler, older API is a
/// better fit for this narrow "find a service, get its host/port" need,
/// and matches this app's preference for the most direct Apple API for
/// the job (see `KeychainStore.swift`'s Security.framework wrapper).
///
/// `@MainActor`-isolated, like `WatchConnectivityManager` itself (see
/// that class's matching doc comment) — `NetServiceBrowser`/`NetService`
/// deliver their delegate callbacks on the main run loop by default, and
/// `discovered` is read directly by `AddIndicatorView`'s body.
@MainActor
@Observable
final class IndicatorProvisioningClient: NSObject {
    /// Must match the mDNS service type
    /// indicator/main/net/provisioning.c registers via mdns_service_add()
    /// ("_sensecap-indicator", "_tcp" there — NetServiceBrowser wants the
    /// combined, dot-terminated form).
    private static let serviceType = "_sensecap-indicator._tcp."
    private static let serviceDomain = "local."

    private let browser = NetServiceBrowser()
    /// Services currently being resolved — kept alive here since
    /// NetService doesn't retain itself while resolving, and Foundation
    /// requires a strong reference for its delegate callbacks to fire.
    private var resolvingServices: [NetService] = []

    /// Indicators discovered (and resolved to a host/port) so far, in
    /// discovery order. `AddIndicatorView` observes this directly.
    private(set) var discovered: [DiscoveredIndicator] = []

    override init() {
        super.init()
        browser.delegate = self
    }

    /// Starts browsing the local network for advertised Indicators. Safe
    /// to call repeatedly (e.g. a pull-to-refresh on `AddIndicatorView`)
    /// — resets `discovered` each time.
    func startBrowsing() {
        discovered = []
        browser.searchForServices(ofType: Self.serviceType, inDomain: Self.serviceDomain)
    }

    /// Stops browsing — call when the discovery screen is dismissed.
    func stopBrowsing() {
        browser.stop()
    }

    /// POSTs `credentials` as JSON to `indicator`'s local `/provision`
    /// endpoint — mirrors the `{device_eui, api_id, api_key}` shape
    /// indicator/main/net/provisioning.c's handler expects. Plain HTTP,
    /// not HTTPS: this never leaves the local Wi-Fi network the phone and
    /// Indicator are both already joined to (see provisioning.c's doc
    /// comment on that trust boundary).
    ///
    /// - Parameters:
    ///   - credentials: This app's already-saved SenseCAP credentials.
    ///   - indicator: The discovered device to send them to.
    /// - Throws: `IndicatorProvisioningError` on any request/HTTP-status failure.
    func provision(_ credentials: Credentials, to indicator: DiscoveredIndicator) async throws {
        var request = URLRequest(url: URL(string: "http://\(indicator.hostName):\(indicator.port)/provision")!)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: [
            "device_eui": credentials.deviceEUI,
            "api_id": credentials.apiID,
            "api_key": credentials.apiKey,
        ])

        let response: URLResponse
        do {
            (_, response) = try await URLSession.shared.data(for: request)
        } catch {
            throw IndicatorProvisioningError.network(error)
        }
        guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
            throw IndicatorProvisioningError.http((response as? HTTPURLResponse)?.statusCode ?? -1)
        }
    }
}

// NetService/NetServiceBrowser predate Swift concurrency and aren't
// Sendable, so these conformances need `@preconcurrency` to tell the
// compiler to trust that (as documented for both types) their delegate
// callbacks always land on the run loop they were scheduled on — the
// main run loop here, since neither is given an explicit one — rather
// than deriving formal Sendability for them the way a WatchConnectivity/
// URLSession-style modern API would already provide.
extension IndicatorProvisioningClient: @preconcurrency NetServiceBrowserDelegate {
    func netServiceBrowser(_ browser: NetServiceBrowser, didFind service: NetService, moreComing: Bool) {
        service.delegate = self
        resolvingServices.append(service)
        service.resolve(withTimeout: 5)
    }

    func netServiceBrowser(_ browser: NetServiceBrowser, didRemove service: NetService, moreComing: Bool) {
        discovered.removeAll { $0.name == service.name }
    }
}

extension IndicatorProvisioningClient: @preconcurrency NetServiceDelegate {
    func netServiceDidResolveAddress(_ sender: NetService) {
        resolvingServices.removeAll { $0 === sender }
        guard let hostName = sender.hostName else { return }
        let indicator = DiscoveredIndicator(name: sender.name, hostName: hostName, port: sender.port)
        if !discovered.contains(indicator) {
            discovered.append(indicator)
        }
    }

    func netService(_ sender: NetService, didNotResolve errorDict: [String: NSNumber]) {
        resolvingServices.removeAll { $0 === sender }
    }
}
