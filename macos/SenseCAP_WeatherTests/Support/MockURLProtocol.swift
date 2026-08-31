import Foundation

/// A stub `URLProtocol` that intercepts every request made through a
/// `URLSession` configured with it, so the networking actors' actual
/// request-building/response-parsing code can be exercised in tests without
/// touching the real network. Registered on an ephemeral `URLSession` (see
/// `makeSession()`) that tests inject into `SenseCAPClient`/`NWSClient`/
/// `OpenMeteoForecastClient`/`AirQualityClient`/`ForecastService` via their
/// `urlSession:` initializer parameter.
final class MockURLProtocol: URLProtocol, @unchecked Sendable {
    /// Set by each test before making a request. Returns
    /// (status code, body, response headers) for the given request, or
    /// throws to simulate a transport-level failure. A single static
    /// handler is sufficient since XCTest runs each test method's body to
    /// completion before starting the next.
    nonisolated(unsafe) static var requestHandler: (@Sendable (URLRequest) throws -> (Int, Data, [String: String]))?

    /// Builds an ephemeral `URLSession` configured to route every request
    /// through this protocol, for a test to inject into the client under test.
    ///
    /// - Returns: A `URLSession` backed by `MockURLProtocol`.
    static func makeSession() -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [MockURLProtocol.self]
        return URLSession(configuration: configuration)
    }

    /// `URLProtocol` override: this protocol handles every request unconditionally.
    override class func canInit(with request: URLRequest) -> Bool { true }

    /// `URLProtocol` override: no canonicalization needed; the request is used as-is.
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    /// `URLProtocol` override: invokes `requestHandler` and reports its
    /// result (or a `.badURL` error if no handler is set) back to the client.
    override func startLoading() {
        guard let handler = MockURLProtocol.requestHandler else {
            client?.urlProtocol(self, didFailWithError: URLError(.badURL))
            return
        }
        do {
            let (status, data, headers) = try handler(request)
            let response = HTTPURLResponse(
                url: request.url ?? URL(string: "https://example.invalid")!,
                statusCode: status,
                httpVersion: "HTTP/1.1",
                headerFields: headers
            )!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        } catch {
            client?.urlProtocol(self, didFailWithError: error)
        }
    }

    /// `URLProtocol` override: no cleanup needed for this stub.
    override func stopLoading() {}
}

/// A single-value mutable box tests use to capture a request from inside
/// `MockURLProtocol.requestHandler` (a `@Sendable` closure, so it can't
/// mutate a plain local `var` under Swift 6 strict concurrency) and inspect
/// it afterwards on the test's own thread. `@unchecked Sendable` is safe
/// here because a test never reads `value` concurrently with the one
/// `startLoading()` call that writes it — same "runs to completion before
/// the next test starts" reasoning as `MockURLProtocol.requestHandler`
/// itself.
final class Box<Value>: @unchecked Sendable {
    /// The captured value, set once by the request handler and read once by the test.
    var value: Value?
}
