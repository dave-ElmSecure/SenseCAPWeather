using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;

namespace SenseCAP_Weather.Views;

/// <summary>The main screen — see DashboardView.xaml's doc comment.</summary>
public partial class DashboardView : UserControl
{
    /// <summary>Fetches Open-Meteo air-quality data.</summary>
    private readonly AirQualityClient _airQualityClient = new();
    // SenseCAP only refreshes "latest telemetry" every ~5 minutes; matches
    // the cadence the Apache backend's own cache uses (see _cache.py).
    /// <summary>Fires every 5 minutes to trigger a background refresh, matching how often SenseCAP's own "latest telemetry" data actually changes.</summary>
    private readonly DispatcherTimer _autoRefreshTimer = new() { Interval = TimeSpan.FromMinutes(5) };
    /// <summary>Cancels the in-flight refresh when a newer one supersedes it (e.g. the auto-refresh timer firing mid-fetch).</summary>
    private CancellationTokenSource? _refreshCts;
    /// <summary>The station's position, used both for the Air Quality tile's fetch and its history-chart source.</summary>
    private DevicePosition? _devicePosition;
    /// <summary>Whether "Change Device / Credentials" was chosen in Settings — acted on after the Settings window closes, so the confirmation dialog appears over the dashboard, not a window that's already gone.</summary>
    private bool _pendingCredentialsReset;

    public DashboardView()
    {
        InitializeComponent();
        Loaded += async (_, _) => await RefreshAllAsync();
        Unloaded += (_, _) =>
        {
            _autoRefreshTimer.Stop();
            _refreshCts?.Cancel();
        };
        _autoRefreshTimer.Tick += async (_, _) => await RefreshAllAsync();
        _autoRefreshTimer.Start();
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
            var airQualityTask = RefreshAirQualityAsync(cts.Token);
            await Task.WhenAll(readingsTask, extremesTask, airQualityTask);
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

    /// <summary>Fetches every measurement's 24-hour low/high and applies it to the tiles already on screen (RenderReadings applies it to tiles built later). Never surfaces an error: the line is supplementary, so on failure the tiles keep whatever they last showed. Mirrors DashboardView.swift's <c>refreshDailyExtremes()</c>.</summary>
    private async Task RefreshDailyExtremesAsync(CancellationToken cancellationToken)
    {
        if (Client is not { } client)
        {
            return;
        }
        try
        {
            var extremes = await client.FetchDailyExtremesAsync(cancellationToken);
            if (cancellationToken.IsCancellationRequested)
            {
                return;
            }
            _dailyExtremes = extremes;
            foreach (var tile in TilesPanel.Children.OfType<TileControl>())
            {
                tile.SetExtremes(tile.MeasurementID is { } id ? _dailyExtremes.GetValueOrDefault(id) : null);
            }
        }
        catch
        {
            // Cancelled or failed — leave the previous values in place.
        }
    }

    /// <summary>Never surfaces an error to the UI — mirrors render_air_quality_tile() on the web (no tile at all on any failure, including no position on file for this device). A single missing tile is low-friction enough not to need its own error banner on top of the SenseCAP one.</summary>
    private async Task RefreshAirQualityAsync(CancellationToken cancellationToken)
    {
        if (Client is not { } client)
        {
            return;
        }
        try
        {
            var info = await client.FetchDeviceInfoAsync(cancellationToken);
            if (cancellationToken.IsCancellationRequested)
            {
                return;
            }
            // Set as soon as we have it, before the Open-Meteo call below —
            // a transient Air Quality failure shouldn't blank out a device
            // name the title already has.
            DeviceNameText.Text = info.Name;
            DeviceNameText.Visibility = string.IsNullOrEmpty(info.Name) ? Visibility.Collapsed : Visibility.Visible;

            var reading = await _airQualityClient.FetchCurrentAsync(info.Position.Latitude, info.Position.Longitude, cancellationToken);
            if (cancellationToken.IsCancellationRequested)
            {
                return;
            }
            _devicePosition = info.Position;
            AddAirQualityTile(reading);

            // The 24-hour low/high line is optional — a failed history
            // fetch just leaves it off rather than dropping the tile.
            try
            {
                var history = await _airQualityClient.FetchHistoryAsync(info.Position.Latitude, info.Position.Longitude, HistoryRange.Day, cancellationToken);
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
        var airQualityTile = TilesPanel.Children.OfType<AirQualityTileControl>().FirstOrDefault();
        TilesPanel.Children.Clear();
        foreach (var reading in readings)
        {
            var tile = new TileControl { Margin = new Thickness(6), Width = 170 };
            tile.SetReading(reading);
            tile.SetExtremes(_dailyExtremes.GetValueOrDefault(reading.MeasurementID));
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
            AsOfText.Text = $"As of {latest.ToLocalTime():f}";
            AsOfText.Visibility = Visibility.Visible;
            EmptyText.Visibility = Visibility.Collapsed;
        }
        else
        {
            AsOfText.Visibility = Visibility.Collapsed;
            EmptyText.Visibility = Visibility.Visible;
        }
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
        tile.Clicked += (_, _) => OpenHistoryChart(ChartSource.ForAirQuality(position), "Air Quality");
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
    /// without rebuilding them. Called whenever tiles are added (both fetches
    /// finish independently, so each re-applies it) and after Settings closes.
    /// </summary>
    private void ApplyTileOrder()
    {
        var tiles = TilesPanel.Children.Cast<UIElement>().ToList();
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

    /// <summary>The dashboard's tiles as Settings → Tile Order rows, in their current display order.</summary>
    /// <returns>One <see cref="TileOrderItem"/> per tile in TilesPanel.</returns>
    private List<TileOrderItem> CurrentTileOrderItems() =>
        TilesPanel.Children.Cast<UIElement>().Select(tile =>
        {
            var id = TileID(tile);
            if (id == TileOrder.AirQualityTileID)
            {
                return new TileOrderItem(id, "Air Quality", "🫁");
            }
            var info = MeasurementInfo.InfoFor(id);
            return new TileOrderItem(id, (tile as TileControl)?.Label ?? info.Label, info.Icon);
        }).ToList();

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
                "This clears your saved device EUI and API credentials. You'll be asked for them again.",
                "Change Device / Credentials",
                MessageBoxButton.OKCancel,
                MessageBoxImage.Warning);
            if (result == MessageBoxResult.OK)
            {
                App.CredentialsStore.Clear();
            }
        }
    }
}
