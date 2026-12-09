using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>One stat tile — see TileControl.xaml's doc comment.</summary>
public partial class TileControl : UserControl
{
    /// <summary>Raised when the tile is clicked (opens its history chart — see DashboardView.xaml.cs).</summary>
    public event EventHandler? Clicked;

    private Reading? _reading;
    /// <summary>This measurement's 24-hour low/high (raw unit), or null to leave the low/high line off — see <see cref="SetExtremes"/>.</summary>
    private ValueRange? _extremes;
    /// <summary>This measurement's 3-hour trend (raw unit), or null for no trend line — see <see cref="SetTrend"/>.</summary>
    private ValueTrend? _trend;
    /// <summary>The feels-like temperature in °C, or null for no line — see <see cref="SetFeelsLike"/>.</summary>
    private double? _feelsLikeC;

    /// <summary>The measurement_id of the reading this tile shows, or null before <see cref="SetReading"/> — lets DashboardView match fetched 24-hour ranges to existing tiles.</summary>
    public string? MeasurementID => _reading?.MeasurementID;

    /// <summary>The displayed reading's title (e.g. "Temperature"), or null before <c>SetReading</c> — used for Settings → Tile Order's rows.</summary>
    public string? Label => _reading?.Label;

    public TileControl()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
        // Re-render on any unit-preference change (Settings) so an
        // already-displayed tile updates immediately with no re-fetch —
        // same reasoning as TileView.swift's own @AppStorage-same-key
        // pattern. Stored as a field so Unloaded can unsubscribe the exact
        // same delegate instance rather than leaking a new closure.
        AppSettings.Instance.PropertyChanged += OnSettingsChanged;
        Unloaded += (_, _) => AppSettings.Instance.PropertyChanged -= OnSettingsChanged;
    }

    private void OnSettingsChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e) => Render();

    /// <summary>Sets the reading this tile displays, rendering immediately.</summary>
    public void SetReading(Reading reading)
    {
        _reading = reading;
        Render();
    }

    /// <summary>Sets (or clears) the 24-hour low/high line, rendering immediately.</summary>
    /// <param name="extremes">The range in SenseCAP's raw unit, or null to hide the line (not loaded, fetch failed, or a measurement it isn't shown for — see SenseCAPClient.ExtremesExcludedMeasurementIDs).</param>
    public void SetExtremes(ValueRange? extremes)
    {
        _extremes = extremes;
        Render();
    }

    /// <summary>Sets (or clears, with null) the 3-hour trend line, rendering immediately.</summary>
    /// <param name="trend">The trend in raw units, or null.</param>
    public void SetTrend(ValueTrend? trend)
    {
        _trend = trend;
        Render();
    }

    /// <summary>Sets (or clears, with null) the feels-like line, rendering immediately.</summary>
    /// <param name="feelsLikeC">The feels-like temperature in °C (see <see cref="FeelsLike"/>), or null.</param>
    public void SetFeelsLike(double? feelsLikeC)
    {
        _feelsLikeC = feelsLikeC;
        Render();
    }

    private void Render()
    {
        if (_reading is not { } reading)
        {
            return;
        }
        var info = MeasurementInfo.InfoFor(reading.MeasurementID);
        IconText.Text = info.Icon;
        LabelText.Text = info.Label;
        ValueText.Text = ReadingFormatter.DisplayString(reading.MeasurementID, reading.Value, reading.Unit, AppSettings.Instance.UnitPreferences);
        if (_extremes is { } extremes)
        {
            // Same formatting (unit conversion, rain's one decimal) as the main value.
            var preferences = AppSettings.Instance.UnitPreferences;
            var low = ReadingFormatter.DisplayString(reading.MeasurementID, extremes.Min, reading.Unit, preferences);
            var high = ReadingFormatter.DisplayString(reading.MeasurementID, extremes.Max, reading.Unit, preferences);
            ExtremesText.Text = $"\u2193 {low}   \u2191 {high}";
            ExtremesText.Visibility = Visibility.Visible;
        }
        else
        {
            ExtremesText.Visibility = Visibility.Collapsed;
        }

        if (_trend is { } trend)
        {
            var text = Trend.DisplayString(trend, reading.MeasurementID, reading.Unit, AppSettings.Instance.UnitPreferences);
            TrendText.Text = $"{Trend.Arrow(Trend.Direction(trend, reading.MeasurementID))} {text}";
            TrendText.Visibility = Visibility.Visible;
        }
        else
        {
            TrendText.Visibility = Visibility.Collapsed;
        }

        if (_feelsLikeC is { } feelsLike)
        {
            FeelsLikeText.Text = Loc.F("Feels like {0}", ReadingFormatter.DisplayString(reading.MeasurementID, feelsLike, reading.Unit, AppSettings.Instance.UnitPreferences));
            FeelsLikeText.Visibility = Visibility.Visible;
        }
        else
        {
            FeelsLikeText.Visibility = Visibility.Collapsed;
        }

        // Wind Direction (4104): rotate the icon by the raw bearing and show its compass label.
        if (reading.MeasurementID == "4104")
        {
            IconRotation.Angle = reading.Value;
            SubText.Text = MeasurementInfo.LocalizedCompassPoint(MeasurementInfo.CompassLabel(reading.Value));
            SubText.Visibility = Visibility.Visible;
            Badge.Visibility = Visibility.Collapsed;
        }
        else if (reading.MeasurementID == "4190") // UV Index: show its risk-tier badge instead.
        {
            IconRotation.Angle = 0;
            SubText.Visibility = Visibility.Collapsed;
            var risk = MeasurementInfo.UvRisk(reading.Value);
            Badge.Set(risk.Label(), risk.SeverityFor());
            Badge.Visibility = Visibility.Visible;
        }
        else
        {
            IconRotation.Angle = 0;
            SubText.Visibility = Visibility.Collapsed;
            Badge.Visibility = Visibility.Collapsed;
        }
    }

    private void RootButton_Click(object sender, RoutedEventArgs e) => Clicked?.Invoke(this, EventArgs.Empty);
}
