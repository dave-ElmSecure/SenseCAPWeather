using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>Mirrors render_air_quality_tile() — see AirQualityTileControl.xaml's doc comment.</summary>
public partial class AirQualityTileControl : UserControl
{
    /// <summary>Raised when the tile is clicked (opens its history chart — see DashboardView.xaml.cs).</summary>
    public event EventHandler? Clicked;

    public AirQualityTileControl()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
    }

    /// <summary>Sets (or clears) the 24-hour AQI low/high line.</summary>
    /// <param name="extremes">The AQI range, or null to hide the line.</param>
    public void SetExtremes(ValueRange? extremes)
    {
        if (extremes is { } range)
        {
            ExtremesText.Text = $"\u2193 {Math.Round(range.Min).ToString(CultureInfo.InvariantCulture)}   \u2191 {Math.Round(range.Max).ToString(CultureInfo.InvariantCulture)}";
            ExtremesText.Visibility = Visibility.Visible;
        }
        else
        {
            ExtremesText.Visibility = Visibility.Collapsed;
        }
    }

    /// <summary>Sets the reading this tile displays.</summary>
    public void SetReading(AirQualityReading reading)
    {
        AqiText.Text = reading.Aqi.ToString(CultureInfo.InvariantCulture);
        var risk = AQIRiskExtensions.Tier(reading.Aqi);
        Badge.Set(risk.Label(), risk.SeverityFor());

        if (reading.Pm2_5 is { } pm25)
        {
            Pm25Text.Text = $"PM2.5 {pm25.ToString("F1", CultureInfo.InvariantCulture)} µg/m³";
            Pm25Text.Visibility = Visibility.Visible;
        }
        else
        {
            Pm25Text.Visibility = Visibility.Collapsed;
        }
    }

    private void RootButton_Click(object sender, RoutedEventArgs e) => Clicked?.Invoke(this, EventArgs.Empty);
}
