using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>7-day PC-location forecast tab — see LocalForecastView.xaml's doc comment.</summary>
public partial class LocalForecastView : UserControl
{
    private readonly LocationProvider _locationProvider = new();
    private readonly ForecastService _forecastService = new();
    private readonly AirQualityClient _airQualityClient = new();
    private IReadOnlyList<HourlyForecastPeriod> _hourly = [];
    private AQIForecast _aqiForecast = AQIForecast.Empty;
    private CancellationTokenSource? _loadCts;

    public LocalForecastView()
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

        LoadingSpinner.Visibility = Visibility.Visible;
        ErrorText.Visibility = Visibility.Collapsed;
        try
        {
            var (latitude, longitude) = await _locationProvider.GetCurrentCoordinateAsync();
            if (cts.Token.IsCancellationRequested)
            {
                return;
            }

            // Widened to a full week, same reasoning as ForecastView's own load.
            var hourlyTask = _forecastService.FetchHourlyAsync(latitude, longitude, 24 * 7, cts.Token);
            var dailyTask = _forecastService.FetchDailyAsync(latitude, longitude, cancellationToken: cts.Token);
            await Task.WhenAll(hourlyTask, dailyTask);
            if (cts.Token.IsCancellationRequested)
            {
                return;
            }
            _hourly = await hourlyTask;
            var daily = await dailyTask;

            try
            {
                _aqiForecast = await _airQualityClient.FetchForecastAsync(latitude, longitude, cancellationToken: cts.Token);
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
