using System.Net.Http;
using System.Net;
using System.Text;

namespace SenseCAP_WeatherTests.Support;

/// <summary>
/// A stub <see cref="HttpMessageHandler"/> that intercepts every request
/// made through an <see cref="HttpClient"/> built on it, so the networking
/// classes' actual request-building/response-parsing code can be exercised
/// in tests without touching the real network. This is the Windows
/// equivalent of the iOS/macOS test suite's <c>MockURLProtocol</c> — same
/// role (a per-test request handler set on a fresh client), different
/// mechanism (.NET's own <c>HttpMessageHandler</c> extension point instead
/// of <c>URLProtocol</c>).
/// </summary>
public sealed class MockHttpMessageHandler : HttpMessageHandler
{
    /// <summary>Set by each test before making a request. Returns the response for the given request, or throws to simulate a transport-level failure.</summary>
    public Func<HttpRequestMessage, HttpResponseMessage>? Handler { get; set; }

    /// <inheritdoc/>
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (Handler == null)
        {
            throw new InvalidOperationException("MockHttpMessageHandler.Handler was not set before the request was made.");
        }
        return Task.FromResult(Handler(request));
    }

    /// <summary>
    /// Builds an <see cref="HttpClient"/> backed by a fresh
    /// <see cref="MockHttpMessageHandler"/>, for a test to inject into the
    /// client under test and then drive via <see cref="SetHandler"/>.
    /// </summary>
    public static (HttpClient Client, MockHttpMessageHandler Handler) CreateClient()
    {
        var handler = new MockHttpMessageHandler();
        return (new HttpClient(handler), handler);
    }

    /// <summary>Convenience for the common case: respond with a fixed status code and JSON string body.</summary>
    /// <param name="statusCode">The HTTP status code to respond with.</param>
    /// <param name="body">The response body text.</param>
    public void RespondWith(int statusCode, string body)
    {
        Handler = _ => new HttpResponseMessage((HttpStatusCode)statusCode)
        {
            Content = new StringContent(body, Encoding.UTF8, "application/json"),
        };
    }
}
