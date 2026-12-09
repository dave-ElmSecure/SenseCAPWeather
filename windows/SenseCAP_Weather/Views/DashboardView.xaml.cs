using System.Globalization;
using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>The main screen — see DashboardView.xaml's doc comment.</summary>
public partial class DashboardView : UserControl
{
    /// <summary>Fetches Open-Meteo air-quality data.</summary>
    private readonly AirQualityClient _airQualityClient = new();
    /// <summary>Fetches National Weather Service alerts for the station's position.</summary>
    private readonly NWSAlertsClient _alertsClient = new();
    /// <summary>The NWS alerts last shown, most severe first — kept when a check fails.</summary>
    private IReadOnlyList<NWSAlert> _nwsAlerts = [];
    // SenseCAP only refreshes "latest telemetry" every ~5 minutes; matches
    // the cadence the Apache backend's own cache uses (see _cache.py).
    /// <summary>Fires every 5 minutes to trigger a background refresh, matching how often SenseCAP's own "latest telemetry" data actually changes.</summary>
    private readonly DispatcherTimer _autoRefreshTimer = new() { Interval = TimeSpan.FromMinutes(5) };
    /// <summary>Re-checks the station warnings every minute, so "no new readings" appears on time even between refreshes.</summary>
    private readonly DispatcherTimer _warningTimer = new() { Interval = TimeSpan.FromMinutes(1) };
    /// <summary>The newest reading's time, or null before any readings — for the staleness warning.</summary>
    private DateTimeOffset? _latestReadingTime;
    /// <summary>The station's SenseCAP health, or null until that fetch first succeeds; kept on a failed refresh.</summary>
    private StationStatus? _stationStatus;
    /// <summary>Temperature's and Barometric Pressure's 3-hour trends (raw units), from the same fetch as <see cref="_dailyExtremes"/> and kept the same way.</summary>
    private IReadOnlyDictionary<string, ValueTrend> _dailyTrends = new Dictionary<string, ValueTrend>();
    /// <summary>The latest readings, for the feels-like calculation (it needs temperature, humidity, and wind together).</summary>
    private IReadOnlyList<Reading> _readings = [];
    /// <summary>Cancels the in-flight refresh when a newer one supersedes it (e.g. the auto-refresh timer firing mid-fetch).</summary>
    private CancellationTokenSource? _refreshCts;
    /// <summary>The station's position, used both for the Air Quality tile's fetch and its history-chart source.</summary>
    private DevicePosition? _devicePosition;
    /// <summary>The station's SenseCAP position for the Sun &amp; Moon, Derived (ET₀) and Radar cards — kept even when the Air Quality fetch fails, unlike <see cref="_devicePosition"/>.</summary>
    private DevicePosition? _stationPosition;
    /// <summary>The last 24 hours of every measurement's readings, from the daily-summary fetch — for the Wind Rose and today's Records line.</summary>
    private IReadOnlyDictionary<string, List<HistoryPoint>> _dailySeries = new Dictionary<string, List<HistoryPoint>>();
    /// <summary>The device's records store, recreated if the device changes.</summary>
    private RecordsStore? _recordsStore;
    /// <summary>The records from the last refresh, or null before the first.</summary>
    private StationRecords? _records;
    /// <summary>The Radar card, kept across rebuilds so its frames aren't re-downloaded every 5 minutes; null until a position is known.</summary>
    private RadarCard? _radarCard;
    /// <summary>The Wind Rose card, created on the first rebuild and kept, so its picked range and fetched 7/30-day roses survive refreshes.</summary>
    private WindRoseCard? _windRoseCard;
    /// <summary>Whether "Change Device / Credentials" was chosen in Settings — acted on after the Settings window closes, so the confirmation dialog appears over the dashboard, not a window that's already gone.</summary>
    private bool _pendingCredentialsReset;

    public DashboardView()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
        Loaded += async (_, _) => await RefreshAllAsync();
        Unloaded += (_, _) =>
        {
            _autoRefreshTimer.Stop();
            _warningTimer.Stop();
            _refreshCts?.Cancel();
        };
        _autoRefreshTimer.Tick += async (_, _) => await RefreshAllAsync();
        _autoRefreshTimer.Start();
        _warningTimer.Tick += (_, _) => UpdateWarnings();
        _warningTimer.Start();
        // The cards format in the user's units, so rebuild them when those change.
        PropertyChangedEventHandler onSettingsChanged = (_, e) =>
        {
            if (e.PropertyName is nameof(AppSettings.TemperatureUnit) or nameof(AppSettings.PressureUnit) or nameof(AppSettings.SpeedUnit))
            {
                RebuildCards();
            }
        };
        AppSettings.Instance.PropertyChanged += onSettingsChanged;
        Unloaded += (_, _) => AppSettings.Instance.PropertyChanged -= onSettingsChanged;
    }

    /// <summary>Each measurement's 24-hour low/high (raw units), keyed by measurement_id, for the tiles' low/high line. Empty until the first fetch succeeds; a failed refresh keeps the previous values rather than blanking them.</summary>
    private IReadOnlyDictionary<string, ValueRange> _dailyExtremes = new Dictionary<string, ValueRange>();

    private SenseCAPClient? Client => App.CredentialsStore.Current is { } credentials ? new SenseCAPClient(credentials) : null;

    private async Task RefreshAllAsync()
    {
        // Only Cancel the superseded refresh here; disposing it is left to
        // the refresh that owns it, in the finally below. Disposing it up
        // front tore down a source that the previous refresh's in-flight
        // requests still held tokens for — and RefreshAirQualityAsync awaits
        // twice in a row, so its second request would register on an
        // already-disposed source and throw ObjectDisposedException (silently
        // dropping the Air Quality tile, since that method catches
        // everything).
        _refreshCts?.Cancel();
        var cts = new CancellationTokenSource();
        _refreshCts = cts;

        try
        {
            var readingsTask = RefreshReadingsAsync(cts.Token);
            var extremesTask = RefreshDailyExtremesAsync(cts.Token);
            var statusTask = RefreshStationStatusAsync(cts.Token);
            var positionedTask = RefreshPositionDependentsAsync(cts.Token);
            await Task.WhenAll(readingsTask, extremesTask, statusTask, positionedTask);
            await RefreshRecordsAsync(cts.Token);
            if (!cts.Token.IsCancellationRequested)
            {
                RebuildCards();
            }
        }
        finally
        {
            // Both halves have finished with the token, so this refresh can
            // release its own source. The field is cleared only when it still
            // points here — a newer refresh may have replaced it mid-flight —
            // so a later Cancel() never reaches a disposed source.
            if (ReferenceEquals(_refreshCts, cts))
            {
                _refreshCts = null;
            }
            cts.Dispose();
        }
    }

    private async Task RefreshReadingsAsync(CancellationToken cancellationToken)
    {
        if (Client is not { } client)
        {
            return;
        }
        LoadingSpinner.Visibility = Visibility.Visible;
        SettingsButton.Visibility = Visibility.Collapsed;
        try
        {
            var readings = await client.FetchLatestReadingsAsync(cancellationToken);
            if (cancellationToken.IsCancellationRequested)
            {
                return;
            }
            RenderReadings(readings);
            ErrorText.Visibility = Visibility.Collapsed;
        }
        catch (OperationCanceledException)
        {
            // A newer refresh superseded this one — not a real failure, so
            // leave whatever's already on screen alone.
        }
        catch (Exception ex)
        {
            ErrorText.Text = ex.Message;
            ErrorText.Visibility = Visibility.Visible;
        }
        finally
        {
            if (!cancellationToken.IsCancellationRequested)
            {
                LoadingSpinner.Visibility = Visibility.Collapsed;
                SettingsButton.Visibility = Visibility.Visible;
            }
        }
    }

    /// <summary>Fetches every measurement's 24-hour low/high and the 3-hour trends, and applies them to the tiles already on screen (RenderReadings applies them to tiles built later). Never surfaces an error: the lines are supplementary, so on failure the tiles keep whatever they last showed. Mirrors DashboardView.swift's <c>refreshDailyExtremes()</c>.</summary>
    private async Task RefreshDailyExtremesAsync(CancellationToken cancellationToken)
    {
        if (Client is not { } client)
        {
            return;
        }
        try
        {
            var summary = await client.FetchDailySummaryAsync(cancellationToken);
            if (cancellationToken.IsCancellationRequested)
            {
                return;
            }
            _dailyExtremes = summary.Extremes;
            _dailyTrends = summary.Trends;
            _dailySeries = summary.Series;
            foreach (var tile in TilesPanel.Children.OfType<TileControl>())
            {
                tile.SetExtremes(tile.MeasurementID is { } id ? _dailyExtremes.GetValueOrDefault(id) : null);
                tile.SetTrend(tile.MeasurementID is { } trendID ? _dailyTrends.GetValueOrDefault(trendID) : null);
            }
        }
        catch
        {
            // Cancelled or failed — leave the previous values in place.
        }
    }

    /// <summary>Fetches the station's SenseCAP health for the warning banner. Never surfaces an error of its own: on failure the previous status is kept (the readings-based staleness warning still works without it). Mirrors DashboardView.swift's <c>refreshStationStatus()</c>.</summary>
    private async Task RefreshStationStatusAsync(CancellationToken cancellationToken)
    {
        if (Client is not { } client)
        {
            return;
        }
        try
        {
            var status = await client.FetchStationStatusAsync(cancellationToken);
            if (cancellationToken.IsCancellationRequested)
            {
                return;
            }
            _stationStatus = status;
            UpdateWarnings();
        }
        catch
        {
            // Cancelled or failed — leave the previous status in place.
        }
    }

    /// <summary>Re-evaluates the station warnings (see <see cref="StationHealth.Warnings"/>) and shows them, one per line, or hides the banner when there are none.</summary>
    private void UpdateWarnings()
    {
        var now = DateTimeOffset.Now;
        var warnings = StationHealth.Warnings(_latestReadingTime, _stationStatus, now);
        WarningText.Text = string.Join("\n", warnings.Select(warning => $"\u26A0 {StationHealth.Message(warning, now)}"));
        WarningText.Visibility = warnings.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    /// <summary>The Temperature tile's feels-like temperature (°C) from the latest temperature, humidity, and wind readings — see <see cref="FeelsLike"/>.</summary>
    /// <returns>The feels-like °C, or null when it doesn't apply.</returns>
    private double? FeelsLikeC()
    {
        double? Value(string id) => _readings.FirstOrDefault(reading => reading.MeasurementID == id)?.Value;
        return Value("4097") is { } air ? FeelsLike.TemperatureC(air, Value("4098"), Value("4105")) : null;
    }

    /// <summary>
    /// Fetches the station's name and position from SenseCAP, then refreshes
    /// the two things that need the position — the NWS alerts and the Air
    /// Quality tile — side by side. Mirrors DashboardView.swift's
    /// <c>refreshPositionDependents()</c>. If the position can't be fetched,
    /// the Air Quality tile is removed and the alerts are left as they were.
    /// </summary>
    /// <param name="cancellationToken">Cancelled when a newer refresh supersedes this one.</param>
    private async Task RefreshPositionDependentsAsync(CancellationToken cancellationToken)
    {
        if (Client is not { } client)
        {
            return;
        }
        DeviceInfo info;
        try
        {
            info = await client.FetchDeviceInfoAsync(cancellationToken);
        }
        catch (OperationCanceledException)
        {
            return;  // Superseded by a newer refresh.
        }
        catch
        {
            _devicePosition = null;
            RemoveAirQualityTile();
            return;
        }
        if (cancellationToken.IsCancellationRequested)
        {
            return;
        }
        // Set as soon as we have it, before the Open-Meteo call — a transient
        // Air Quality failure shouldn't blank out a device name the title
        // already has.
        _stationPosition = info.Position;
        DeviceNameText.Text = info.Name;
        DeviceNameText.Visibility = string.IsNullOrEmpty(info.Name) ? Visibility.Collapsed : Visibility.Visible;
        await Task.WhenAll(RefreshAlertsAsync(info.Position, cancellationToken), RefreshAirQualityAsync(info.Position, cancellationToken));
    }

    /// <summary>
    /// Fetches the NWS alerts for the station's position and shows them as
    /// banners. On failure keeps the alerts already shown and adds a
    /// "couldn't check" note, mirroring _nws_alerts.py's build_alerts_html();
    /// a position outside NWS coverage simply has no alerts. Never throws.
    /// </summary>
    /// <param name="position">The station's SenseCAP position.</param>
    /// <param name="cancellationToken">Cancelled when a newer refresh supersedes this one.</param>
    private async Task RefreshAlertsAsync(DevicePosition position, CancellationToken cancellationToken)
    {
        string? error = null;
        try
        {
            _nwsAlerts = await _alertsClient.FetchActiveAsync(position.Latitude, position.Longitude, cancellationToken);
        }
        catch (OperationCanceledException)
        {
            return;  // Superseded by a newer refresh — leave the banners as they are.
        }
        catch (Exception ex)
        {
            error = ex.Message;
        }
        if (cancellationToken.IsCancellationRequested)
        {
            return;
        }
        NWSAlertViews.Fill(AlertsPanel, _nwsAlerts, error, Window.GetWindow(this));
    }

    /// <summary>Never surfaces an error to the UI — mirrors render_air_quality_tile() on the web (no tile at all on any failure). A single missing tile is low-friction enough not to need its own error banner on top of the SenseCAP one.</summary>
    /// <param name="position">The station's SenseCAP position.</param>
    /// <param name="cancellationToken">Cancelled when a newer refresh supersedes this one.</param>
    private async Task RefreshAirQualityAsync(DevicePosition position, CancellationToken cancellationToken)
    {
        try
        {
            var reading = await _airQualityClient.FetchCurrentAsync(position.Latitude, position.Longitude, cancellationToken);
            if (cancellationToken.IsCancellationRequested)
            {
                return;
            }
            _devicePosition = position;
            AddAirQualityTile(reading);

            // The 24-hour low/high line is optional — a failed history
            // fetch just leaves it off rather than dropping the tile.
            try
            {
                var history = await _airQualityClient.FetchHistoryAsync(position.Latitude, position.Longitude, HistoryRange.Day, cancellationToken);
                if (!cancellationToken.IsCancellationRequested)
                {
                    TilesPanel.Children.OfType<AirQualityTileControl>().FirstOrDefault()?.SetExtremes(ValueRange.Of(history.Select(point => point.Value)));
                }
            }
            catch (OperationCanceledException)
            {
                throw;
            }
            catch
            {
                // No low/high line this cycle.
            }
        }
        catch (OperationCanceledException)
        {
            // Superseded by a newer refresh — leave the tile as it is.
        }
        catch
        {
            _devicePosition = null;
            RemoveAirQualityTile();
        }
    }

    /// <summary>Backfills a few missing days into the records store and recomputes the records with today's readings. Never surfaces an error; on failure the previous records stay. Mirrors DashboardView.swift's <c>refreshRecords()</c>.</summary>
    private async Task RefreshRecordsAsync(CancellationToken cancellationToken)
    {
        if (App.CredentialsStore.Current is not { } credentials)
        {
            return;
        }
        if (_recordsStore is null || _recordsStoreEUI != credentials.DeviceEUI)
        {
            _recordsStore = new RecordsStore(credentials.DeviceEUI);
            _recordsStoreEUI = credentials.DeviceEUI;
        }
        try
        {
            _records = await _recordsStore.RefreshAsync(new SenseCAPClient(credentials), _dailySeries, DateTimeOffset.Now, cancellationToken);
        }
        catch
        {
            // Cancelled or failed — keep the previous records.
        }
    }

    /// <summary>The device the records store was opened for.</summary>
    private string? _recordsStoreEUI;

    /// <summary>The latest value of one measurement, or null.</summary>
    private double? LatestValue(string measurementID) => _readings.FirstOrDefault(r => r.MeasurementID == measurementID)?.Value;

    /// <summary>Rebuilds the station cards below the tiles from the current state (each card is skipped when it has nothing to show).</summary>
    private void RebuildCards()
    {
        var units = AppSettings.Instance.UnitPreferences;
        var now = DateTimeOffset.Now;
        CardsPanel.Children.Clear();
        if (_stationPosition is { } position)
        {
            CardsPanel.Children.Add(StationCards.SunMoon(Astronomy.Summary(position.Latitude, position.Longitude, now)));
        }
        if (StationCards.Derived(LatestValue("4097"), LatestValue("4098"), LatestValue("4105"),
                                 _dailyExtremes.GetValueOrDefault("4097"), _stationPosition?.Latitude, _records, units, now) is { } derived)
        {
            CardsPanel.Children.Add(derived);
        }
        if (_records is { } records && StationCards.Records(records, units) is { } recordsCard)
        {
            CardsPanel.Children.Add(recordsCard);
        }
        _windRoseCard ??= new WindRoseCard(() => Client);
        var dayRose = _dailySeries.Count == 0 ? null
            : WindRose.FromSeries(_dailySeries.GetValueOrDefault(WindRose.DirectionID) ?? [], _dailySeries.GetValueOrDefault(WindRose.SpeedID) ?? []);
        _ = _windRoseCard.UpdateAsync(dayRose, units);
        CardsPanel.Children.Add(_windRoseCard);
        if (_stationPosition is { } radarPosition)
        {
            _radarCard ??= new RadarCard(radarPosition.Latitude, radarPosition.Longitude);
            CardsPanel.Children.Add(_radarCard);
        }
    }

    /// <summary>
    /// Rebuilds the SenseCAP tiles. The Air Quality tile is owned by
    /// <see cref="RefreshAirQualityAsync"/>, which runs concurrently with the
    /// fetch feeding this method (see <see cref="RefreshAllAsync"/>) — so it's
    /// lifted out and re-appended rather than cleared away here. Clearing it
    /// outright made the tile appear or vanish depending purely on which of the
    /// two fetches happened to finish first.
    /// </summary>
    private void RenderReadings(IReadOnlyList<Reading> readings)
    {
        _readings = readings;
        var feelsLikeC = FeelsLikeC();
        var airQualityTile = TilesPanel.Children.OfType<AirQualityTileControl>().FirstOrDefault();
        TilesPanel.Children.Clear();
        foreach (var reading in readings)
        {
            var tile = new TileControl { Margin = new Thickness(6), Width = 170 };
            tile.SetReading(reading);
            tile.SetExtremes(_dailyExtremes.GetValueOrDefault(reading.MeasurementID));
            tile.SetTrend(_dailyTrends.GetValueOrDefault(reading.MeasurementID));
            tile.SetFeelsLike(reading.MeasurementID == "4097" ? feelsLikeC : null);
            tile.Clicked += (_, _) => OpenHistoryChart(ChartSource.ForSenseCAP(reading.MeasurementID), reading.Label);
            TilesPanel.Children.Add(tile);
        }
        if (airQualityTile != null)
        {
            TilesPanel.Children.Add(airQualityTile);
        }
        ApplyTileOrder();

        if (readings.Count > 0)
        {
            var latest = readings.Max(r => r.Time);
            _latestReadingTime = latest;
            AsOfText.Text = Loc.F("As of {0}", latest.ToLocalTime().ToString("f", CultureInfo.CurrentCulture));
            AsOfText.Visibility = Visibility.Visible;
            EmptyText.Visibility = Visibility.Collapsed;
        }
        else
        {
            AsOfText.Visibility = Visibility.Collapsed;
            EmptyText.Visibility = Visibility.Visible;
            _latestReadingTime = null;
        }
        UpdateWarnings();
    }

    private void AddAirQualityTile(AirQualityReading reading)
    {
        RemoveAirQualityTile();
        if (_devicePosition is not { } position)
        {
            return;
        }
        var tile = new AirQualityTileControl { Margin = new Thickness(6), Width = 170 };
        tile.SetReading(reading);
        tile.Clicked += (_, _) => OpenHistoryChart(ChartSource.ForAirQuality(position), Loc.T("Air Quality"));
        TilesPanel.Children.Add(tile);
        ApplyTileOrder();
    }

    /// <summary>The tile ID (see <see cref="TileOrder"/>) of one of TilesPanel's children.</summary>
    /// <param name="tile">A TileControl or AirQualityTileControl from TilesPanel.</param>
    /// <returns>Its measurement_id, <see cref="TileOrder.AirQualityTileID"/> for the Air Quality tile, or "" for anything else.</returns>
    private static string TileID(UIElement tile) => tile switch
    {
        AirQualityTileControl => TileOrder.AirQualityTileID,
        TileControl reading => reading.MeasurementID ?? "",
        _ => "",
    };

    /// <summary>
    /// Rearranges TilesPanel's existing tiles into the user's saved order
    /// (<see cref="AppSettings.TileOrderStorage"/>, via <see cref="TileOrder.Ordered"/>)
    /// without rebuilding them, and collapses the ones switched off
    /// (<see cref="AppSettings.HiddenTilesStorage"/>) — they stay in the panel
    /// so Settings → Tile Order still lists them. Called whenever tiles are
    /// added (both fetches finish independently, so each re-applies it) and
    /// after Settings closes.
    /// </summary>
    private void ApplyTileOrder()
    {
        var tiles = TilesPanel.Children.Cast<UIElement>().ToList();
        var hidden = TileOrder.Decode(AppSettings.Instance.HiddenTilesStorage).ToHashSet();
        foreach (var tile in tiles)
        {
            tile.Visibility = hidden.Contains(TileID(tile)) ? Visibility.Collapsed : Visibility.Visible;
        }
        var order = TileOrder.Ordered(tiles.Select(TileID), TileOrder.Decode(AppSettings.Instance.TileOrderStorage));
        var sorted = tiles.OrderBy(tile => order.IndexOf(TileID(tile))).ToList();
        if (sorted.SequenceEqual(tiles))
        {
            return;
        }
        TilesPanel.Children.Clear();
        foreach (var tile in sorted)
        {
            TilesPanel.Children.Add(tile);
        }
    }

    /// <summary>The dashboard's tiles as Settings → Tile Order rows, in their current display order (hidden ones included and marked, so they can be switched back on).</summary>
    /// <returns>One <see cref="TileOrderItem"/> per tile in TilesPanel.</returns>
    private List<TileOrderItem> CurrentTileOrderItems()
    {
        var hidden = TileOrder.Decode(AppSettings.Instance.HiddenTilesStorage).ToHashSet();
        return TilesPanel.Children.Cast<UIElement>().Select(tile =>
        {
            var id = TileID(tile);
            if (id == TileOrder.AirQualityTileID)
            {
                return new TileOrderItem(id, Loc.T("Air Quality"), "🫁", hidden.Contains(id));
            }
            var info = MeasurementInfo.InfoFor(id);
            return new TileOrderItem(id, (tile as TileControl)?.Label ?? info.Label, info.Icon, hidden.Contains(id));
        }).ToList();
    }

    private void RemoveAirQualityTile()
    {
        var existing = TilesPanel.Children.OfType<AirQualityTileControl>().FirstOrDefault();
        if (existing != null)
        {
            TilesPanel.Children.Remove(existing);
        }
    }

    private void OpenHistoryChart(ChartSource source, string label)
    {
        var window = new HistoryChartWindow(source, label) { Owner = Window.GetWindow(this) };
        window.ShowDialog();
    }

    private void SettingsButton_Click(object sender, RoutedEventArgs e)
    {
        var window = new SettingsWindow(CurrentTileOrderItems()) { Owner = Window.GetWindow(this) };
        window.ShowDialog();
        ApplyTileOrder();
        if (window.CredentialsResetRequested)
        {
            _pendingCredentialsReset = true;
        }
        if (_pendingCredentialsReset)
        {
            _pendingCredentialsReset = false;
            var result = MessageBox.Show(
                Window.GetWindow(this),
                Loc.T("This clears your saved device EUI and API credentials. You'll be asked for them again."),
                Loc.T("Change Device / Credentials"),
                MessageBoxButton.OKCancel,
                MessageBoxImage.Warning);
            if (result == MessageBoxResult.OK)
            {
                App.CredentialsStore.Clear();
            }
        }
    }
}
