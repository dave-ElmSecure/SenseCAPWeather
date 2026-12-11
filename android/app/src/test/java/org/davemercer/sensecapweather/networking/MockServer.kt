package org.davemercer.sensecapweather.networking

import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import java.util.Collections

/**
 * A MockWebServer that answers every request through [handler] and records each one — the JVM
 * equivalent of the iOS tests' MockURLProtocol.
 */
class MockServer {
    val server = MockWebServer().apply { start() }
    val requests: MutableList<RecordedRequest> = Collections.synchronizedList(mutableListOf())

    /** Base URL of the server, without a trailing slash. */
    val base: String get() = server.url("/").toString().trimEnd('/')

    /** Answers each request with (status, body). */
    fun respond(handler: (RecordedRequest) -> Pair<Int, String>) {
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requests.add(request)
                val (code, body) = handler(request)
                return MockResponse.Builder().code(code).body(body).build()
            }
        }
    }

    fun close() = server.close()
}
