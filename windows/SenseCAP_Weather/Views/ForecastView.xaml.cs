using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>7-day station forecast tab — see ForecastView.xaml's doc comment.</summary>
public partial class ForecastView : UserControl
{
    /// <summary>Fetches the NWS (or Open-Meteo fallback) forecast.</summary>
    private readonly ForecastService _forecastService = new();
    /// <summary>Fetches Open-Meteo air-quality data.</summary>
    private readonly AirQualityClient _airQualityClient = new();
    /// <summary>Hourly forecast periods, widened to a full week so any day's card can show its own hourly breakdown.</summary>
    private IReadOnlyList<HourlyForecastPeriod> _hourly = [];
    private AQIForecast _aqiForecast = AQIForecast.Empty;
    private CancellationTokenSource? _loadCts;

    public ForecastView()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
        Loaded += async (_, _) => await LoadAsync();
        Unloaded += (_, _) => _loadCts?.Cancel();
    }

    private async Task LoadAsync()
    {
        _loadCts?.Cancel();
        var cts = new CancellationTokenSource();
        _loadCts = cts;

        if (App.CredentialsStore.Current is not { } credentials)
        {
            return;
        }
        LoadingSpinner.Visibility = Visibility.Visible;
        ErrorText.Visibility = Visibility.Collapsed;
        try
        {
            var client = new SenseCAPClient(credentials);
            var info = await client.FetchDeviceInfoAsync(cts.Token);
            // Set as soon as we have it — a later NWS/AQI failure shouldn't
            // blank out a subtitle this screen already has.
            SubtitleText.Text = info.Name != null ? Loc.F("at {0}", info.Name) : "";
            SubtitleText.Visibility = info.Name != null ? Visibility.Visible : Visibility.Collapsed;

            // Widened to a full week — NWS's own hourly horizon is usually
            // shorter than that, but asking for more than it has just
            // returns whatever's available. This lets any of the 7-Day
            // Forecast's cards show its own hourly breakdown without a
            // second network round trip.
            var hourlyTask = _forecastService.FetchHourlyAsync(info.Position.Latitude, info.Position.Longitude, 24 * 7, cts.Token);
            var dailyTask = _forecastService.FetchDailyAsync(info.Position.Latitude, info.Position.Longitude, cancellationToken: cts.Token);
            await Task.WhenAll(hourlyTask, dailyTask);
            if (cts.Token.IsCancellationRequested)
            {
                return;
            }
            _hourly = await hourlyTask;
            var daily = await dailyTask;

            // AQI has its own, separate failure mode — never let that take
            // down the NWS forecast; just omit the AQI figures that
            // couldn't be resolved.
            try
            {
                _aqiForecast = await _airQualityClient.FetchForecastAsync(info.Position.Latitude, info.Position.Longitude, cancellationToken: cts.Token);
            }
            catch
            {
                _aqiForecast = AQIForecast.Empty;
            }

            RenderDays(daily);
            ErrorText.Visibility = Visibility.Collapsed;
        }
        catch (OperationCanceledException)
        {
            // A newer refresh superseded this one.
        }
        catch (Exception ex)
        {
            ErrorText.Text = Loc.F("Forecast unavailable: {0}", ex.Message);
            ErrorText.Visibility = Visibility.Visible;
        }
        finally
        {
            if (!cts.Token.IsCancellationRequested)
            {
                LoadingSpinner.Visibility = Visibility.Collapsed;
            }
        }
    }

    private void RenderDays(IReadOnlyList<DailyForecastPeriod> daily)
    {
        DaysPanel.Children.Clear();
        foreach (var day in daily)
        {
            var card = new DayForecastCard { Margin = new Thickness(6) };
            card.Set(day, _aqiForecast.DailyAqi(day.Date));
            card.Clicked += (_, _) => OpenDay(day);
            DaysPanel.Children.Add(card);
        }
    }

    private void OpenDay(DailyForecastPeriod day)
    {
        var hours = _hourly.Where(h => h.Time.ToLocalTime().Date == day.Date.ToLocalTime().Date).ToList();
        if (hours.Count == 0)
        {
            MessageBox.Show(Window.GetWindow(this), Loc.T("No hourly forecast is available for this day."), Loc.T("No Forecast Available"), MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        var window = new DayHourlyForecastWindow(day, hours, _aqiForecast) { Owner = Window.GetWindow(this) };
        window.ShowDialog();
    }
}
