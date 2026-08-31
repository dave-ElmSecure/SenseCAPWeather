using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;

namespace SenseCAP_Weather.Views;

/// <summary>One stat tile — see TileControl.xaml's doc comment.</summary>
public partial class TileControl : UserControl
{
    /// <summary>Raised when the tile is clicked (opens its history chart — see DashboardView.xaml.cs).</summary>
    public event EventHandler? Clicked;

    private Reading? _reading;

    public TileControl()
    {
        InitializeComponent();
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

        // Wind Direction (4104): rotate the icon by the raw bearing and show its compass label.
        if (reading.MeasurementID == "4104")
        {
            IconRotation.Angle = reading.Value;
            SubText.Text = MeasurementInfo.CompassLabel(reading.Value);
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
