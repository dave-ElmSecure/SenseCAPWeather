using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>One card in a 7-Day Forecast grid — see DayForecastCard.xaml's doc comment.</summary>
public partial class DayForecastCard : UserControl
{
    /// <summary>Raised when the card is clicked (opens its hourly-breakdown sheet — see ForecastView/LocalForecastView).</summary>
    public event EventHandler? Clicked;

    private DailyForecastPeriod? _period;
    private int? _aqi;

    public DayForecastCard()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
        AppSettings.Instance.PropertyChanged += OnSettingsChanged;
        Unloaded += (_, _) => AppSettings.Instance.PropertyChanged -= OnSettingsChanged;
    }

    private void OnSettingsChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e) => Render();

    /// <summary>Sets the period (and, when available, that date's max AQI) this card displays.</summary>
    public void Set(DailyForecastPeriod period, int? aqi)
    {
        _period = period;
        _aqi = aqi;
        Render();
    }

    private void Render()
    {
        if (_period is not { } period)
        {
            return;
        }
        var preferences = AppSettings.Instance.UnitPreferences;
        var today = DateTime.Today;
        var localDate = period.Date.ToLocalTime().Date;
        DayText.Text = localDate == today ? Loc.T("Today")
            : localDate == today.AddDays(1) ? Loc.T("Tomorrow")
            : period.Date.ToLocalTime().ToString("ddd", CultureInfo.CurrentCulture);

        IconText.Text = period.IconKey.Icon();

        var high = ForecastUnitConversion.ConvertTemperature(period.High, period.Unit, preferences.Temperature);
        HighText.Text = high is { } h ? $"{h}{preferences.Temperature.Symbol()}" : "—";
        var low = ForecastUnitConversion.ConvertTemperature(period.Low, period.Unit, preferences.Temperature);
        LowText.Text = low is { } l ? $"{l}°" : "";

        var windSpeed = ForecastUnitConversion.ConvertWindText(period.WindSpeed, preferences.Speed);
        if (windSpeed != null)
        {
            WindText.Text = string.Join(" ", new[] { MeasurementInfo.LocalizedCompassPoint(period.WindDirection), windSpeed }.Where(s => s != null));
            WindText.Visibility = Visibility.Visible;
        }
        else
        {
            WindText.Visibility = Visibility.Collapsed;
        }

        var windGust = ForecastUnitConversion.ConvertWindText(period.WindGust, preferences.Speed);
        if (windGust != null)
        {
            GustText.Text = Loc.F("Gusts {0}", windGust);
            GustText.Visibility = Visibility.Visible;
        }
        else
        {
            GustText.Visibility = Visibility.Collapsed;
        }

        if (_aqi is { } aqi)
        {
            AqiBadge.Set(Loc.F("AQI {0}", aqi), AQIRiskExtensions.Tier(aqi).SeverityFor());
            AqiBadge.Visibility = Visibility.Visible;
        }
        else
        {
            AqiBadge.Visibility = Visibility.Collapsed;
        }

        ConditionText.Text = period.ShortForecast;
    }

    private void RootButton_Click(object sender, RoutedEventArgs e) => Clicked?.Invoke(this, EventArgs.Empty);
}
