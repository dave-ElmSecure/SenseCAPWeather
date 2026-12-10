import ImageIO
import MapKit
import SwiftUI
import UniformTypeIdentifiers

/// The Radar card: RainViewer's past ~2 hours of radar frames, animated over
/// an Apple map centred on the station, with RainViewer's required
/// attribution. Mirrors the web dashboard's Leaflet radar, and
/// ios/SenseCAP_Weather/Views/RadarCard.swift line for line apart from the
/// map wrapper (an NSViewRepresentable).
///
/// The animation lives in `RadarMapView.Coordinator`, not here, because it
/// has to know which frames have finished loading: every frame stays on the
/// map as its own overlay (only the current one visible), and the player
/// skips any frame whose tiles aren't in yet. Swapping a single overlay per
/// step — the first version — made MapKit build a fresh renderer and refetch
/// the tiles every 0.7 s, so the map flashed blank between frames.
struct RadarCard: View {
    /// The station's position (the card isn't shown without one).
    let position: DevicePosition

    /// The tile host and frames, once loaded.
    @State private var maps: RainViewerClient.Maps?
    /// Whether the frames are cycling.
    @State private var playing = true
    /// The frame on screen, reported by the map for the time label.
    @State private var shownFrame: RainViewerClient.Frame?
    /// Set when the frame list couldn't be loaded and there's nothing to show.
    @State private var failed = false
    /// Whether the map is waiting for radar data, reported by the map; shows
    /// `RadarWaitingBanner` over it.
    @State private var waiting = false

    /// How often the frame list is reloaded. RainViewer adds a frame every
    /// 10 minutes and drops frames older than about 2 hours, so a card left
    /// open on a list fetched once would end up pointing at expired tiles.
    static let reloadInterval: Duration = .seconds(600)

    var body: some View {
        StationCard(title: "Radar") {
            if failed {
                Text("Radar unavailable right now.").font(.caption).foregroundStyle(.secondary)
            } else {
                HStack {
                    Button(playing ? String(localized: "Pause") : String(localized: "Play")) { playing.toggle() }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    Spacer()
                    if let shownFrame {
                        Text(Date(timeIntervalSince1970: shownFrame.time).formatted(date: .omitted, time: .shortened))
                            .font(.caption).foregroundStyle(.secondary).monospacedDigit()
                    }
                }
                RadarMapView(position: position, maps: maps, playing: playing,
                             onWaitingChanged: { waiting = $0 }) { frame in
                    shownFrame = frame
                }
                .frame(height: 300)
                .overlay(alignment: .top) {
                    if waiting { RadarWaitingBanner() }
                }
                .animation(.easeInOut(duration: 0.2), value: waiting)
                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                Link("Weather data by RainViewer", destination: URL(string: "https://www.rainviewer.com/")!)
                    .font(.caption2)
            }
        }
        .task {
            // Loads now, then keeps the frame list fresh while the card is
            // on screen (the task is cancelled when it goes away).
            while !Task.isCancelled {
                await load()
                try? await Task.sleep(for: Self.reloadInterval)
            }
        }
    }

    /// Loads the frame list. A failed reload keeps the frames already shown;
    /// only a failure with nothing loaded yet shows the "unavailable" note.
    private func load() async {
        do {
            let loaded = try await RainViewerClient().fetchMaps()
            if !loaded.radar.past.isEmpty {
                maps = loaded
                failed = false
            } else if maps == nil {
                failed = true
            }
        } catch {
            if maps == nil { failed = true }
        }
    }
}

/// The banner across the top of the radar map while it's waiting for radar
/// data from RainViewer: the frame list hasn't loaded yet, or the frame on
/// screen is missing tiles (still loading, failed and waiting to retry, or
/// held back by RainViewer's rate limit).
private struct RadarWaitingBanner: View {
    var body: some View {
        HStack(spacing: 6) {
            ProgressView().controlSize(.small)
            Text("Waiting for radar data from RainViewer…")
        }
        .font(.caption)
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .background(.regularMaterial, in: Capsule())
        .padding(8)
        .accessibilityElement(children: .combine)
        .transition(.opacity)
    }
}

/// One radar tile's address: frame template plus Web Mercator z/x/y.
struct RadarTileKey: Hashable, Sendable {
    /// The frame's tile URL template.
    let template: String
    /// Zoom, ≤ `RainViewerClient.maxZoom`.
    let z: Int
    /// Column.
    let x: Int
    /// Row.
    let y: Int

    /// The tile's URL.
    var url: URL? {
        URL(string: template.replacingOccurrences(of: "{z}", with: "\(z)")
            .replacingOccurrences(of: "{x}", with: "\(x)")
            .replacingOccurrences(of: "{y}", with: "\(y)"))
    }
}

/// Fetches and keeps decoded RainViewer tiles in memory, shared by the
/// radar renderer (which draws from it) and the map coordinator (which
/// prefetches every frame and asks which are complete). Thread-safe: the
/// renderer draws on MapKit's background queues.
///
/// Failed fetches back off rather than retry at once. The renderer asks
/// for every missing tile each time it redraws, and redraws whenever a fetch
/// ends, so an immediate retry made a loop: fail, redraw, fetch, fail...
/// RainViewer allows 500 tile requests a minute per IP address (the
/// iPhone, Mac and anything else at home share one). Once it answered 429,
/// that loop kept the limit exceeded, and the radar blank, for as long as the
/// map was on screen. So a failed tile waits `retryDelay` before it's
/// fetched again, and a 429 pauses every fetch for its Retry-After.
final class RadarTileStore: @unchecked Sendable {
    /// Most tiles kept; past this the oldest-fetched are dropped. 13 frames
    /// of a zoomed-in 3×3 neighbourhood fit several times over.
    static let capacity = 600

    /// Seconds a tile whose fetch failed (any reason but a 429) waits before
    /// it's fetched again. Meanwhile it counts as done, so the frame it's
    /// in still plays with a gap rather than holding the animation back.
    static let retryDelay: TimeInterval = 30

    /// Seconds every fetch pauses after a 429 that has no usable
    /// Retry-After header. RainViewer's limit is per 60-second window, and
    /// its 429s say `retry-after: 60`.
    static let rateLimitPause: TimeInterval = 60

    /// Where tiles are fetched from (a stub session in tests).
    private let session: URLSession
    /// The current time (a hand-moved clock in tests).
    private let now: @Sendable () -> Date

    /// Guards everything below.
    private let lock = NSLock()
    /// Decoded tiles.
    private var images: [RadarTileKey: CGImage] = [:]
    /// Fetch order of `images`, oldest first, for eviction.
    private var order: [RadarTileKey] = []
    /// Tiles being fetched.
    private var inFlight: Set<RadarTileKey> = []
    /// Tiles whose fetch failed, each with when it may be fetched again.
    /// They count as done, so one missing tile can't hold a frame back
    /// forever, and are fetched again on the first request after that time.
    private var failed: [RadarTileKey: Date] = [:]
    /// Until when every fetch is paused after a 429, or nil.
    private var pausedUntil: Date?

    /// - Parameters:
    ///   - session: The session tiles are fetched with.
    ///   - now: Returns the current time.
    init(session: URLSession = .shared, now: @escaping @Sendable () -> Date = { Date() }) {
        self.session = session
        self.now = now
    }

    /// The decoded tile, if cached.
    func image(_ key: RadarTileKey) -> CGImage? {
        lock.lock()
        defer { lock.unlock() }
        return images[key]
    }

    /// Whether every key's tile is loaded (none missing, in flight or failed).
    ///
    /// - Parameter keys: The tiles to check.
    /// - Returns: True if all are in memory (also true for no keys).
    func hasAll(_ keys: [RadarTileKey]) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return keys.allSatisfy { images[$0] != nil }
    }

    /// Whether every key has been fetched (or has failed), and at least one
    /// succeeded.
    func isComplete(_ keys: [RadarTileKey]) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return keys.contains { images[$0] != nil }
            && keys.allSatisfy { images[$0] != nil || failed[$0] != nil }
    }

    /// Starts fetching a tile, unless it's cached, already in flight,
    /// waiting out `retryDelay` after a failure, or fetches are paused after
    /// a 429. A skipped call does nothing, and never calls `done`.
    ///
    /// - Parameter done: Called on the main queue when this fetch ends.
    func fetch(_ key: RadarTileKey, done: @escaping @MainActor @Sendable () -> Void) {
        let time = now()
        lock.lock()
        let waiting = (failed[key].map { time < $0 } ?? false) || (pausedUntil.map { time < $0 } ?? false)
        let skip = images[key] != nil || inFlight.contains(key) || waiting
        if !skip {
            inFlight.insert(key)
            failed[key] = nil
        }
        lock.unlock()
        guard !skip, let url = key.url else { return }
        session.dataTask(with: url) { [weak self] data, response, _ in
            let http = response as? HTTPURLResponse
            var image: CGImage?
            if let data, http?.statusCode == 200,
               let source = CGImageSourceCreateWithData(data as CFData, nil) {
                image = CGImageSourceCreateImageAtIndex(source, 0, nil)
            }
            let rateLimited = http?.statusCode == 429
            let pause = rateLimited ? Self.retryAfter(http?.value(forHTTPHeaderField: "Retry-After")) : nil
            self?.finish(key, image: image, pause: pause)
            DispatchQueue.main.async { MainActor.assumeIsolated { done() } }
        }.resume()
    }

    /// Seconds to pause after a 429, from its Retry-After header: a whole
    /// number of seconds, 1…3600, else `rateLimitPause`. (The HTTP-date
    /// form isn't used by RainViewer and falls back to the default too.)
    ///
    /// - Parameter header: The Retry-After header's value, or nil.
    /// - Returns: The pause in seconds, 1…3600.
    static func retryAfter(_ header: String?) -> TimeInterval {
        guard let seconds = header.flatMap({ Int($0.trimmingCharacters(in: .whitespaces)) }),
              (1...3600).contains(seconds) else { return rateLimitPause }
        return TimeInterval(seconds)
    }

    /// Records a finished fetch, evicting the oldest tiles past `capacity`.
    ///
    /// - Parameters:
    ///   - key: The tile fetched.
    ///   - image: The decoded tile, or nil if the fetch failed.
    ///   - pause: For a 429, how many seconds to pause every fetch; nil otherwise.
    private func finish(_ key: RadarTileKey, image: CGImage?, pause: TimeInterval?) {
        let time = now()
        lock.lock()
        defer { lock.unlock() }
        inFlight.remove(key)
        guard let image else {
            if let pause {
                let until = time.addingTimeInterval(pause)
                pausedUntil = max(pausedUntil ?? until, until)
                failed[key] = until
            } else {
                failed[key] = time.addingTimeInterval(Self.retryDelay)
            }
            return
        }
        images[key] = image
        order.append(key)
        while order.count > Self.capacity {
            images[order.removeFirst()] = nil
        }
    }
}

/// Web Mercator tile maths shared by the renderer and the prefetcher.
enum RadarTiles {
    /// The tile zoom MapKit's `zoomScale` corresponds to, for 256-point
    /// tiles, clamped to 0…20.
    static func zoom(forScale zoomScale: MKZoomScale) -> Int {
        let z = log2(MKMapSize.world.width * Double(zoomScale) / 256).rounded()
        return Int(min(20, max(0, z)))
    }

    /// The (x, y) tiles at zoom `z` overlapping a map rect.
    static func tiles(in rect: MKMapRect, z: Int) -> [(x: Int, y: Int)] {
        let n = 1 << z
        let size = MKMapSize.world.width / Double(n)
        let x0 = max(0, Int(floor(rect.minX / size))), x1 = min(n - 1, Int(floor((rect.maxX - 1) / size)))
        let y0 = max(0, Int(floor(rect.minY / size))), y1 = min(n - 1, Int(floor((rect.maxY - 1) / size)))
        guard x0 <= x1, y0 <= y1 else { return [] }
        return (y0...y1).flatMap { y in (x0...x1).map { (x: $0, y: y) } }
    }

    /// The source tile (zoom ≤ `RainViewerClient.maxZoom`) a display tile is
    /// cut from, and which cell of it — RainViewer's free tiles stop at zoom
    /// 7, so deeper display tiles are upscaled crops of their zoom-7 ancestor.
    static func source(template: String, z: Int, x: Int, y: Int) -> (key: RadarTileKey, shift: Int, subX: Int, subY: Int) {
        let shift = max(0, z - RainViewerClient.maxZoom)
        let sx = x >> shift, sy = y >> shift
        return (RadarTileKey(template: template, z: z - shift, x: sx, y: sy), shift, x - (sx << shift), y - (sy << shift))
    }

    /// The map rect covered by tile (z, x, y).
    static func mapRect(z: Int, x: Int, y: Int) -> MKMapRect {
        let size = MKMapSize.world.width / Double(1 << z)
        return MKMapRect(x: Double(x) * size, y: Double(y) * size, width: size, height: size)
    }
}

/// A world-sized overlay the radar renderer paints into.
final class RadarOverlay: NSObject, MKOverlay {
    /// Required by MKOverlay; unused for a world-spanning overlay.
    let coordinate = CLLocationCoordinate2D(latitude: 0, longitude: 0)
    /// The whole map.
    let boundingMapRect = MKMapRect.world
}

/// Draws the current radar frame from `RadarTileStore`. Switching frames
/// is just `setNeedsDisplay()`: the tiles are already decoded in memory, so
/// there's nothing to fetch and no blank gap — unlike swapping
/// `MKTileOverlay`s, which refetched every step (and whose renderer alpha
/// can't be used to hide/show frames: MapKit bakes it into drawn tiles).
final class RadarRenderer: MKOverlayRenderer, @unchecked Sendable {
    /// Where the tiles come from.
    let store: RadarTileStore
    /// Told (on the main queue) the display zoom MapKit is drawing at, so
    /// the coordinator can prefetch every frame at that zoom.
    var onZoom: (@MainActor @Sendable (Int) -> Void)?

    /// Guards `template` and `lastZoom` (drawing is on background queues).
    private let lock = NSLock()
    /// The frame to draw (nil = nothing).
    private var template: String?
    /// The last zoom reported through `onZoom`.
    private var lastZoom: Int?

    /// - Parameters:
    ///   - overlay: The `RadarOverlay`.
    ///   - store: The shared tile cache.
    init(overlay: RadarOverlay, store: RadarTileStore) {
        self.store = store
        super.init(overlay: overlay)
        alpha = 0.7
    }

    /// Shows a frame (or none).
    func show(template: String?) {
        lock.lock()
        let changed = self.template != template
        self.template = template
        lock.unlock()
        if changed { setNeedsDisplay() }
    }

    /// The frame being drawn.
    private var currentTemplate: String? {
        lock.lock()
        defer { lock.unlock() }
        return template
    }

    override func canDraw(_ mapRect: MKMapRect, zoomScale: MKZoomScale) -> Bool {
        let z = RadarTiles.zoom(forScale: zoomScale)
        lock.lock()
        let report = lastZoom != z
        lastZoom = z
        lock.unlock()
        if report, let onZoom {
            DispatchQueue.main.async { MainActor.assumeIsolated { onZoom(z) } }
        }
        guard let template = currentTemplate else { return false }
        var ready = true
        for tile in RadarTiles.tiles(in: mapRect, z: z) {
            let source = RadarTiles.source(template: template, z: z, x: tile.x, y: tile.y)
            if store.image(source.key) == nil {
                ready = false
                store.fetch(source.key) { [weak self] in self?.setNeedsDisplay(mapRect, zoomScale: zoomScale) }
            }
        }
        return ready
    }

    override func draw(_ mapRect: MKMapRect, zoomScale: MKZoomScale, in context: CGContext) {
        guard let template = currentTemplate else { return }
        let z = RadarTiles.zoom(forScale: zoomScale)
        context.setAlpha(alpha)
        context.interpolationQuality = .medium
        for tile in RadarTiles.tiles(in: mapRect, z: z) {
            let source = RadarTiles.source(template: template, z: z, x: tile.x, y: tile.y)
            guard let image = store.image(source.key) else { continue }
            let cells = 1 << source.shift
            let cellWidth = image.width / cells, cellHeight = image.height / cells
            guard cellWidth > 0, cellHeight > 0,
                  let cell = image.cropping(to: CGRect(x: source.subX * cellWidth, y: source.subY * cellHeight,
                                                       width: cellWidth, height: cellHeight)) else { continue }
            let rect = self.rect(for: RadarTiles.mapRect(z: z, x: tile.x, y: tile.y))
            // The context is y-down; CGContext.draw puts an image's first
            // row at the bottom, so flip around the tile.
            context.saveGState()
            context.translateBy(x: rect.minX, y: rect.maxY)
            context.scaleBy(x: 1, y: -1)
            context.draw(cell, in: CGRect(origin: .zero, size: rect.size))
            context.restoreGState()
        }
    }
}

/// An MKMapView with one `RadarOverlay`, animating the current frame
/// through its `RadarRenderer`.
struct RadarMapView: NSViewRepresentable {
    /// Map centre.
    let position: DevicePosition
    /// The frames to show, or nil before the first load.
    let maps: RainViewerClient.Maps?
    /// Whether to cycle through the frames.
    let playing: Bool
    /// Told when the map starts or stops waiting for radar data (see
    /// `Coordinator.isWaiting`), for the card's banner.
    let onWaitingChanged: (Bool) -> Void
    /// Told which frame is on screen, for the card's time label.
    let onFrameShown: (RainViewerClient.Frame) -> Void

    /// Roughly zoom 6 across a 300 pt map: about 1,500 km.
    static let initialSpanMeters: CLLocationDistance = 1_500_000

    /// Closest the map may zoom: about 50 km across — tiles past zoom 7 are
    /// upscaled (see `RadarTiles.source`), so this is about how far the
    /// radar stays readable rather than a hard tile limit.
    static let minimumDistance: CLLocationDistance = 50_000

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeNSView(context: Context) -> MKMapView {
        let map = MKMapView()
        map.delegate = context.coordinator
        let centre = CLLocationCoordinate2D(latitude: position.latitude, longitude: position.longitude)
        map.setRegion(MKCoordinateRegion(center: centre, latitudinalMeters: Self.initialSpanMeters,
                                         longitudinalMeters: Self.initialSpanMeters), animated: false)
        map.cameraZoomRange = MKMapView.CameraZoomRange(minCenterCoordinateDistance: Self.minimumDistance)
        map.pointOfInterestFilter = .excludingAll
        let pin = MKPointAnnotation()
        pin.coordinate = centre
        pin.title = String(localized: "Station", comment: "Map pin marking the weather station")
        map.addAnnotation(pin)
        context.coordinator.attach(to: map)
        return map
    }

    func updateNSView(_ map: MKMapView, context: Context) {
        context.coordinator.onFrameShown = onFrameShown
        context.coordinator.onWaitingChanged = onWaitingChanged
        context.coordinator.update(maps: maps, playing: playing)
    }

    static func dismantleNSView(_ map: MKMapView, coordinator: Coordinator) {
        coordinator.stop()
    }

    /// Owns the overlay, the prefetching and the animation.
    @MainActor
    final class Coordinator: NSObject, MKMapViewDelegate {
        /// Step between frames, like the web page.
        static let frameInterval: TimeInterval = 0.7

        /// Seconds the map has to keep waiting for radar data before the
        /// banner appears, so normal loading (well under a second) after a
        /// pan or zoom doesn't flash it.
        static let bannerDelay: TimeInterval = 1

        /// Seconds between checks while waiting: each updates the banner and
        /// asks again for tiles whose retry time has passed. Nothing else
        /// would ask while the animation is paused and the map is still.
        static let checkInterval: TimeInterval = 1

        /// Reports the frame on screen.
        var onFrameShown: ((RainViewerClient.Frame) -> Void)?
        /// Reports when waiting for radar data starts and stops.
        var onWaitingChanged: ((Bool) -> Void)?

        /// The map (weak: the view owns the coordinator).
        private weak var map: MKMapView?
        /// Decoded tiles for every frame.
        private let store = RadarTileStore()
        /// The single radar overlay.
        private let overlay = RadarOverlay()
        /// Its renderer, once MapKit asks for it.
        private var renderer: RadarRenderer?
        /// Tile host, for templates.
        private var host = ""
        /// Frames in order, oldest first.
        private var frames: [RainViewerClient.Frame] = []
        /// Index into `frames` on screen, or nil before any frame is ready.
        private var current: Int?
        /// The display zoom MapKit last drew at.
        private var zoom: Int?
        /// The stepping timer while playing.
        private var timer: Timer?
        /// Whether the frames are cycling.
        private var playing = true
        /// The waiting state last reported through `onWaitingChanged`.
        private var reportedWaiting = false
        /// Reports waiting once `bannerDelay` has passed, if still waiting.
        private var pendingWaiting: Task<Void, Never>?
        /// Runs `check()` every `checkInterval`.
        private var checkTimer: Timer?

        /// Adds the overlay to a new map, and starts the waiting checks.
        func attach(to map: MKMapView) {
            self.map = map
            map.addOverlay(overlay, level: .aboveRoads)
            let t = Timer(timeInterval: Self.checkInterval, repeats: true) { [weak self] _ in
                MainActor.assumeIsolated { self?.check() }
            }
            RunLoop.main.add(t, forMode: .common)
            checkTimer = t
        }

        /// Applies a new frame list and play state.
        func update(maps: RainViewerClient.Maps?, playing: Bool) {
            if let maps, maps.host != host || maps.radar.past.map(\.path) != frames.map(\.path) {
                let shownPath = current.map { frames[$0].path }
                host = maps.host
                frames = maps.radar.past
                current = shownPath.flatMap { path in frames.firstIndex { $0.path == path } }
                prefetch()
            }
            self.playing = playing
            if playing, timer == nil {
                let t = Timer(timeInterval: Self.frameInterval, repeats: true) { [weak self] _ in
                    MainActor.assumeIsolated { self?.step() }
                }
                RunLoop.main.add(t, forMode: .common)
                timer = t
            } else if !playing, timer != nil {
                timer?.invalidate()
                timer = nil
            }
            if !playing || current == nil { showNewestReady() }
        }

        /// Stops the animation and the checks (the map is going away).
        func stop() {
            timer?.invalidate()
            timer = nil
            checkTimer?.invalidate()
            checkTimer = nil
            pendingWaiting?.cancel()
            pendingWaiting = nil
        }

        /// Whether the map is waiting for radar data: no frame is on screen
        /// yet (the frame list or its first tiles are still coming), or the
        /// frame on screen is missing some of its tiles (loading, failed and
        /// waiting to retry, or held back by RainViewer's rate limit).
        private var isWaiting: Bool {
            guard let current else { return true }
            return !store.hasAll(neededTiles(current))
        }

        /// Brings the banner up to date: hides it at once when nothing's
        /// missing, and shows it if waiting lasts `bannerDelay`.
        private func updateWaiting() {
            guard isWaiting else {
                pendingWaiting?.cancel()
                pendingWaiting = nil
                report(waiting: false)
                return
            }
            guard !reportedWaiting, pendingWaiting == nil else { return }
            pendingWaiting = Task { [weak self] in
                try? await Task.sleep(for: .seconds(Self.bannerDelay))
                guard let self, !Task.isCancelled else { return }
                self.pendingWaiting = nil
                if self.isWaiting { self.report(waiting: true) }
            }
        }

        /// Tells the card about a change in waiting. Deferred to the next
        /// main-queue turn, because this can run during a SwiftUI view
        /// update (via `update(maps:playing:)`), where changing the card's
        /// state isn't allowed.
        private func report(waiting: Bool) {
            guard waiting != reportedWaiting else { return }
            reportedWaiting = waiting
            DispatchQueue.main.async { [weak self] in self?.onWaitingChanged?(waiting) }
        }

        /// Every `checkInterval`: updates the banner and, while waiting,
        /// asks again for missing tiles (the store skips any still in
        /// flight or waiting out a retry delay or rate-limit pause).
        private func check() {
            if isWaiting {
                prefetch()
                renderer?.setNeedsDisplay()
            }
            updateWaiting()
        }

        /// A frame's template.
        private func template(_ index: Int) -> String {
            RainViewerClient.tileTemplate(host: host, frame: frames[index])
        }

        /// The source tiles frame `index` needs for what's on screen now.
        private func neededTiles(_ index: Int) -> [RadarTileKey] {
            guard let map, let zoom else { return [] }
            let t = template(index)
            let keys = RadarTiles.tiles(in: map.visibleMapRect, z: zoom).map {
                RadarTiles.source(template: t, z: zoom, x: $0.x, y: $0.y).key
            }
            return Array(Set(keys))
        }

        /// Whether frame `index` can be shown without missing tiles.
        private func isReady(_ index: Int) -> Bool {
            store.isComplete(neededTiles(index))
        }

        /// Fetches every frame's on-screen tiles, newest first.
        private func prefetch() {
            for index in frames.indices.reversed() {
                for key in neededTiles(index) {
                    store.fetch(key) { [weak self] in self?.tileArrived() }
                }
            }
        }

        /// Shows something as soon as possible, and keeps a paused map on
        /// the newest frame.
        private func tileArrived() {
            if current == nil || !playing { showNewestReady() }
            updateWaiting()
        }

        /// Shows the newest frame whose tiles are complete.
        private func showNewestReady() {
            if let newest = frames.indices.last(where: isReady) { show(newest) }
        }

        /// Advances to the next complete frame, wrapping; stays put if none.
        private func step() {
            guard !frames.isEmpty else { return }
            let start = current ?? frames.count - 1
            for offset in 1...frames.count {
                let index = (start + offset) % frames.count
                if isReady(index) {
                    show(index)
                    return
                }
            }
        }

        /// Draws frame `index`.
        private func show(_ index: Int) {
            guard frames.indices.contains(index) else { return }
            current = index
            renderer?.show(template: template(index))
            onFrameShown?(frames[index])
            updateWaiting()
        }

        /// MapKit is drawing at a new zoom. The first time (the map's first
        /// draw), prefetches every frame for it. Later changes don't, since a
        /// pinch passes through several zooms, and fetching all 13 frames at
        /// each one is a burst of hundreds of tiles against RainViewer's 500
        /// a minute. The renderer fetches the frame on screen as it draws,
        /// and `regionDidChangeAnimated` prefetches the rest once the
        /// gesture ends.
        private func zoomChanged(_ z: Int) {
            let first = zoom == nil
            zoom = z
            if first { prefetch() }
            if current == nil { showNewestReady() }
            updateWaiting()
        }

        func mapView(_ mapView: MKMapView, regionDidChangeAnimated animated: Bool) {
            prefetch()
            updateWaiting()
        }

        func mapView(_ mapView: MKMapView, rendererFor overlay: MKOverlay) -> MKOverlayRenderer {
            guard let radar = overlay as? RadarOverlay else { return MKOverlayRenderer(overlay: overlay) }
            let renderer = RadarRenderer(overlay: radar, store: store)
            renderer.onZoom = { [weak self] z in self?.zoomChanged(z) }
            if let current { renderer.show(template: template(current)) }
            self.renderer = renderer
            return renderer
        }
    }
}
