using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>One card in a day's 24-Hour Forecast sheet — see HourForecastCard.xaml's doc comment.</summary>
public partial class HourForecastCard : UserControl
{
    private HourlyForecastPeriod? _period;
    private int? _aqi;

    public HourForecastCard()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
        AppSettings.Instance.PropertyChanged += OnSettingsChanged;
        Unloaded += (_, _) => AppSettings.Instance.PropertyChanged -= OnSettingsChanged;
    }

    private void OnSettingsChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e) => Render();

    /// <summary>Sets the period (and, when available, the nearest AQI figure) this card displays.</summary>
    public void Set(HourlyForecastPeriod period, int? aqi)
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
        TimeText.Text = period.Time.ToLocalTime().ToString("h:mm tt", CultureInfo.CurrentCulture);
        IconText.Text = period.IconKey.Icon();

        var temperature = ForecastUnitConversion.ConvertTemperature(period.Temperature, period.Unit, preferences.Temperature);
        TemperatureText.Text = temperature is { } t ? $"{t}{preferences.Temperature.Symbol()}" : "—";

        if (period.Pop is { } pop && pop > 0)
        {
            PopText.Text = $"{pop}%";
            PopText.Visibility = Visibility.Visible;
        }
        else
        {
            PopText.Visibility = Visibility.Collapsed;
        }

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
            GustText.Text = Loc.F("G {0}", windGust);
            GustText.Visibility = Visibility.Visible;
        }
        else
        {
            GustText.Visibility = Visibility.Collapsed;
        }

        if (_aqi is { } aqi)
        {
            AqiText.Text = Loc.F("AQI {0}", aqi);
            AqiText.Foreground = new SolidColorBrush(SeverityColor(AQIRiskExtensions.Tier(aqi).SeverityFor()));
            AqiText.Visibility = Visibility.Visible;
        }
        else
        {
            AqiText.Visibility = Visibility.Collapsed;
        }
    }

    private Color SeverityColor(Severity severity) => severity switch
    {
        Severity.Good => ((SolidColorBrush)FindResource("Brush.Severity.Good")).Color,
        Severity.Warning => ((SolidColorBrush)FindResource("Brush.Severity.Warning")).Color,
        Severity.Serious => ((SolidColorBrush)FindResource("Brush.Severity.Serious")).Color,
        _ => ((SolidColorBrush)FindResource("Brush.Severity.Critical")).Color,
    };
}
