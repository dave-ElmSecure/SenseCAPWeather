using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;

namespace SenseCAP_Weather.Views;

/// <summary>
/// Where a HistoryChartWindow's data comes from — mirrors the web
/// dashboard's <c>data-chart-source</c> tile attribute (see
/// current_weather.py) and Views/HistoryChartView.swift's <c>ChartSource</c>
/// enum: SenseCAP tiles chart a measurement_id via
/// <see cref="SenseCAPClient.FetchHistoryAsync"/>; the Air Quality tile
/// isn't a SenseCAP measurement, so it charts via
/// <see cref="AirQualityClient"/> instead, using the station's position
/// rather than a measurement ID.
/// </summary>
public sealed class ChartSource
{
    public string? MeasurementID { get; }
    public DevicePosition? Position { get; }
    public bool IsAirQuality => Position != null;

    private ChartSource(string? measurementID, DevicePosition? position)
    {
        MeasurementID = measurementID;
        Position = position;
    }

    public static ChartSource ForSenseCAP(string measurementID) => new(measurementID, null);
    public static ChartSource ForAirQuality(DevicePosition position) => new(null, position);
}

/// <summary>Tap-a-tile history chart — see HistoryChartWindow.xaml's doc comment.</summary>
public partial class HistoryChartWindow : Window
{
    /// <summary>Measurement IDs whose y-axis reserves 10% of the plotted range as headroom above and below the data, rather than a tight-to-data fit — mirrors HistoryChartView.swift's <c>paddedYAxisMeasurementIDs</c> (Temperature and Barometric Pressure, whose readings tend to hover in a narrow band where a tight fit reads as more volatile than it is).</summary>
    private static readonly HashSet<string> PaddedYAxisMeasurementIDs = ["4097", "4101"];

    private readonly ChartSource _source;
    private readonly AirQualityClient _airQualityClient = new();
    private HistoryRange _range = HistoryRange.Day;
    private CancellationTokenSource? _loadCts;
    /// <summary>Raw points from the last successful load, in SenseCAP's own unit — re-converted (not re-fetched) on a unit-preference change, same as HistoryChartView.swift's <c>convertedPoints</c>.</summary>
    private IReadOnlyList<HistoryPoint> _rawPoints = [];
    private string _unit = "";
    /// <summary>The plotted (converted) points behind the current drawing, kept around so mouse-move can find the nearest one without recomputing.</summary>
    private readonly List<(Point Screen, HistoryPoint Point)> _plotted = [];

    /// <summary>Set for the duration of <c>InitializeComponent()</c>, so the control-initialization events it raises don't run handlers that expect a fully-built window — see <see cref="Range_Checked"/>.</summary>
    private bool _initializing = true;

    public HistoryChartWindow(ChartSource source, string label)
    {
        InitializeComponent();
        _source = source;
        Title = label;
        TitleText.Text = label;
        AppSettings.Instance.PropertyChanged += OnSettingsChanged;
        Closed += (_, _) =>
        {
            AppSettings.Instance.PropertyChanged -= OnSettingsChanged;
            _loadCts?.Cancel();
        };
        Loaded += async (_, _) => await LoadAsync(_range);
        _initializing = false;
    }

    private void OnSettingsChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e) => Redraw();

    private async void Range_Checked(object sender, RoutedEventArgs e)
    {
        // DayRange's IsChecked="True" fires this partway through
        // InitializeComponent(), before the controls declared further down the
        // XAML (LoadingSpinner et al.) have been created — so LoadAsync would
        // dereference a null field. Skip it then; the Loaded handler below does
        // the initial load. Same guard SettingsWindow uses for the same reason.
        if (_initializing)
        {
            return;
        }
        _range = sender switch
        {
            _ when ReferenceEquals(sender, DayRange) => HistoryRange.Day,
            _ when ReferenceEquals(sender, WeekRange) => HistoryRange.Week,
            _ when ReferenceEquals(sender, MonthRange) => HistoryRange.Month,
            _ => HistoryRange.Day,
        };
        await LoadAsync(_range);
    }

    private async Task LoadAsync(HistoryRange range)
    {
        // Only Cancel the superseded load here — disposing it is the job of
        // whichever LoadAsync owns it, in its own finally below. Disposing it
        // here used to kill a CancellationTokenSource that an in-flight
        // LoadAsync was still going to read `cts.Token` from after its await
        // resumed; that getter throws ObjectDisposedException on a disposed
        // source, and it was reached from this method's own finally block, so
        // it escaped every catch and surfaced as an unhandled exception on the
        // async void Range_Checked handler — i.e. switching chart ranges
        // faster than a load completed crashed the app.
        _loadCts?.Cancel();
        var cts = new CancellationTokenSource();
        _loadCts = cts;
        // Captured once, up front: CancellationToken is a struct that keeps
        // working (IsCancellationRequested included) after its source is
        // disposed, unlike the CancellationTokenSource.Token getter it comes
        // from. Everything below reads this, never cts.Token.
        var token = cts.Token;

        LoadingSpinner.Visibility = Visibility.Visible;
        ErrorText.Visibility = Visibility.Collapsed;
        EmptyText.Visibility = Visibility.Collapsed;
        try
        {
            IReadOnlyList<HistoryPoint> points;
            if (_source.IsAirQuality)
            {
                points = await _airQualityClient.FetchHistoryAsync(_source.Position!.Latitude, _source.Position.Longitude, range, token);
            }
            else if (App.CredentialsStore.Current is { } credentials)
            {
                var client = new SenseCAPClient(credentials);
                if (_source.MeasurementID == RainAccumulation.MeasurementID)
                {
                    // Rain Accumulation can't be drawn as the series SenseCAP
                    // reports (a running total since the station was last
                    // reset, which only ever climbs). Every point is instead
                    // the rain that fell in the 24 hours ending at that point
                    // — which is why this fetches a further 24 hours of
                    // lead-in history beyond the charted range and then drops
                    // it: the leftmost drawn point needs a full window behind
                    // it too. See RainAccumulation.TrailingTotals.
                    var raw = await client.FetchHistoryAsync(
                        _source.MeasurementID!, range, token, RainAccumulation.TrailingWindow);
                    points = RainAccumulation.TrailingTotals(raw, DateTimeOffset.UtcNow - range.Span());
                }
                else
                {
                    points = await client.FetchHistoryAsync(_source.MeasurementID!, range, token);
                }
            }
            else
            {
                points = [];
            }
            if (token.IsCancellationRequested)
            {
                return;
            }
            _rawPoints = points;
            Redraw();
        }
        catch (OperationCanceledException)
        {
            // A newer range selection superseded this load — the new
            // range's load is already on its way in behind this one.
        }
        catch (Exception ex)
        {
            // Don't leave a previous range's min/max on screen beside an error.
            ExtremesPanel.Visibility = Visibility.Collapsed;
            ErrorText.Text = ex.Message;
            ErrorText.Visibility = Visibility.Visible;
        }
        finally
        {
            if (!token.IsCancellationRequested)
            {
                LoadingSpinner.Visibility = Visibility.Collapsed;
            }
            // This load owns `cts` and is now done with it, so this is the
            // one safe place to dispose it. Clearing the field first (only
            // when it still points here — a newer load may have replaced it
            // while this one was awaiting) keeps a later Cancel() from
            // reaching a disposed source.
            if (ReferenceEquals(_loadCts, cts))
            {
                _loadCts = null;
            }
            cts.Dispose();
        }
    }

    private void ChartCanvas_SizeChanged(object sender, SizeChangedEventArgs e) => Redraw();

    private void Redraw()
    {
        ChartCanvas.Children.Clear();
        _plotted.Clear();

        if (_rawPoints.Count == 0)
        {
            ExtremesPanel.Visibility = Visibility.Collapsed;
            EmptyText.Visibility = ErrorText.Visibility == Visibility.Visible ? Visibility.Collapsed : Visibility.Visible;
            return;
        }
        EmptyText.Visibility = Visibility.Collapsed;

        var width = ChartCanvas.ActualWidth;
        var height = ChartCanvas.ActualHeight;
        if (width <= 0 || height <= 0)
        {
            return;
        }

        var preferences = AppSettings.Instance.UnitPreferences;
        var converted = new List<(DateTimeOffset Date, double Value)>();
        foreach (var point in _rawPoints)
        {
            if (_source.IsAirQuality)
            {
                converted.Add((point.Date, point.Value));
                _unit = "AQI";
            }
            else
            {
                var fallback = MeasurementInfo.InfoFor(_source.MeasurementID!).Unit;
                var (value, unit) = ReadingFormatter.ChartValue(_source.MeasurementID!, point.Value, fallback, preferences);
                converted.Add((point.Date, value));
                _unit = unit;
            }
        }

        // Taken here, before any axis padding/zero-anchoring below widens
        // minY/maxY: these are the true extremes of the plotted series.
        ShowExtremes(converted.Min(p => p.Value), converted.Max(p => p.Value));

        const double leftMargin = 56, bottomMargin = 26, topMargin = 8, rightMargin = 12;
        var plotLeft = leftMargin;
        var plotTop = topMargin;
        var plotWidth = Math.Max(1, width - leftMargin - rightMargin);
        var plotHeight = Math.Max(1, height - topMargin - bottomMargin);

        var minX = converted.Min(p => p.Date.ToUnixTimeMilliseconds());
        var maxX = converted.Max(p => p.Date.ToUnixTimeMilliseconds());
        var spanX = Math.Max(1, maxX - minX);

        var minY = converted.Min(p => p.Value);
        var maxY = converted.Max(p => p.Value);
        if (!_source.IsAirQuality && PaddedYAxisMeasurementIDs.Contains(_source.MeasurementID!))
        {
            if (minY == maxY)
            {
                minY -= 1;
                maxY += 1;
            }
            var pad = (maxY - minY) * 0.1;
            minY -= pad;
            maxY += pad;
        }
        else if (!_source.IsAirQuality && _source.MeasurementID == RainAccumulation.MeasurementID)
        {
            // Rainfall is a quantity, not a level: "no rain" is a meaningful
            // zero and the filled area under the line reads against it, so
            // this axis is anchored at 0 rather than fitted to the data's own
            // (possibly all-zero) range. Mirrors HistoryChartView.swift's
            // paddedYDomain.
            minY = 0;
            maxY = maxY > 0 ? maxY * 1.1 : 1;
        }
        else if (minY == maxY)
        {
            minY -= 1;
            maxY += 1;
        }
        var spanY = maxY - minY;

        double ScreenX(long epochMs) => plotLeft + (epochMs - minX) / (double)spanX * plotWidth;
        double ScreenY(double value) => plotTop + (1 - (value - minY) / spanY) * plotHeight;

        DrawYAxis(minY, maxY, plotLeft, plotTop, plotHeight);
        DrawXAxis(converted, plotLeft, plotTop, plotWidth, plotHeight);

        var screenPoints = converted.Select(p => new Point(ScreenX(p.Date.ToUnixTimeMilliseconds()), ScreenY(p.Value))).ToList();
        for (var i = 0; i < converted.Count; i++)
        {
            _plotted.Add((screenPoints[i], new HistoryPoint(converted[i].Date, converted[i].Value)));
        }

        // Area fill, closed down to the plot's bottom edge.
        var areaPoints = new PointCollection(screenPoints)
        {
            new Point(screenPoints[^1].X, plotTop + plotHeight),
            new Point(screenPoints[0].X, plotTop + plotHeight),
        };
        var accent = (Brush)FindResource("Brush.Accent");
        var accentColor = ((SolidColorBrush)accent).Color;
        ChartCanvas.Children.Add(new Polygon
        {
            Points = areaPoints,
            Fill = new SolidColorBrush(Color.FromArgb(30, accentColor.R, accentColor.G, accentColor.B)),
        });

        // The line itself — straight segments (see this file's doc comment on why, vs. Swift Charts' Catmull-Rom smoothing).
        ChartCanvas.Children.Add(new Polyline
        {
            Points = new PointCollection(screenPoints),
            Stroke = accent,
            StrokeThickness = 2,
            StrokeLineJoin = PenLineJoin.Round,
            StrokeStartLineCap = PenLineCap.Round,
            StrokeEndLineCap = PenLineCap.Round,
        });
    }

    /// <summary>Fills in and shows the min/max row above the chart — see HistoryChartWindow.xaml's ExtremesPanel.</summary>
    /// <param name="min">Lowest plotted value, already in the display unit (<see cref="_unit"/>); any finite double, &lt;= <paramref name="max"/>.</param>
    /// <param name="max">Highest plotted value, in the same unit; any finite double, &gt;= <paramref name="min"/>.</param>
    private void ShowExtremes(double min, double max)
    {
        MinText.Text = FormatExtreme(min);
        MaxText.Text = FormatExtreme(max);
        ExtremesPanel.Visibility = Visibility.Visible;
    }

    /// <summary>Formats one min/max figure with its unit — the same formatting the tooltip uses, except that the two rain measurements ("4113", "4213") always get exactly one decimal place, matching their dashboard tiles. Mirrors HistoryChartView.swift's <c>formatExtreme</c>.</summary>
    /// <param name="value">A value already in the display unit; any finite double.</param>
    /// <returns>e.g. "12.3 °F", "0.0 mm", or "42 AQI"; just the number if <see cref="_unit"/> is empty.</returns>
    private string FormatExtreme(double value)
    {
        var isRain = !_source.IsAirQuality && (_source.MeasurementID == "4113" || _source.MeasurementID == RainAccumulation.MeasurementID);
        var number = isRain ? value.ToString("F1", CultureInfo.InvariantCulture) : ReadingFormatter.FormatValue(value);
        return string.IsNullOrEmpty(_unit) ? number : $"{number} {_unit}";
    }

    private void DrawYAxis(double minY, double maxY, double plotLeft, double plotTop, double plotHeight)
    {
        const int tickCount = 4;
        var border = (Brush)FindResource("Brush.Border");
        var secondaryText = (Brush)FindResource("Brush.TextSecondary");
        for (var i = 0; i <= tickCount; i++)
        {
            var fraction = i / (double)tickCount;
            var value = maxY - fraction * (maxY - minY);
            var y = plotTop + fraction * plotHeight;

            var gridline = new Line { X1 = plotLeft, Y1 = y, X2 = ChartCanvas.ActualWidth - 12, Y2 = y, Stroke = border, StrokeThickness = 1, Opacity = 0.5 };
            ChartCanvas.Children.Add(gridline);

            var label = new TextBlock { Text = ReadingFormatter.FormatValue(value), FontSize = 10, Foreground = secondaryText };
            Canvas.SetLeft(label, 0);
            Canvas.SetTop(label, y - 7);
            ChartCanvas.Children.Add(label);
        }
    }

    private void DrawXAxis(List<(DateTimeOffset Date, double Value)> points, double plotLeft, double plotTop, double plotWidth, double plotHeight)
    {
        const int tickCount = 4;
        var secondaryText = (Brush)FindResource("Brush.TextSecondary");
        var format = _range switch
        {
            HistoryRange.Day => "h:mm tt",
            HistoryRange.Week => "ddd M/d",
            _ => "MMM d",
        };
        var minTime = points.Min(p => p.Date);
        var maxTime = points.Max(p => p.Date);
        var span = maxTime - minTime;
        for (var i = 0; i <= tickCount; i++)
        {
            var fraction = i / (double)tickCount;
            var time = minTime + span * fraction;
            var x = plotLeft + fraction * plotWidth;
            var label = new TextBlock { Text = time.ToLocalTime().ToString(format, CultureInfo.CurrentCulture), FontSize = 10, Foreground = secondaryText };
            Canvas.SetTop(label, plotTop + plotHeight + 6);
            ChartCanvas.Children.Add(label);
            // Rough centering now that the label has a measured width.
            label.Loaded += (_, _) => Canvas.SetLeft(label, Math.Max(0, x - label.ActualWidth / 2));
            Canvas.SetLeft(label, x);
        }
    }

    private Ellipse? _crosshairDot;
    private Line? _crosshairLine;
    private Border? _tooltip;

    private void ChartCanvas_MouseMove(object sender, MouseEventArgs e)
    {
        if (_plotted.Count == 0)
        {
            return;
        }
        var position = e.GetPosition(ChartCanvas);
        var nearest = _plotted.OrderBy(p => Math.Abs(p.Screen.X - position.X)).First();

        RemoveCrosshair();
        var accent = (Brush)FindResource("Brush.Accent");
        _crosshairLine = new Line
        {
            X1 = nearest.Screen.X, X2 = nearest.Screen.X, Y1 = 0, Y2 = ChartCanvas.ActualHeight - 26,
            Stroke = accent, StrokeThickness = 1, StrokeDashArray = [3, 3], Opacity = 0.5,
        };
        ChartCanvas.Children.Add(_crosshairLine);

        _crosshairDot = new Ellipse { Width = 8, Height = 8, Fill = accent };
        Canvas.SetLeft(_crosshairDot, nearest.Screen.X - 4);
        Canvas.SetTop(_crosshairDot, nearest.Screen.Y - 4);
        ChartCanvas.Children.Add(_crosshairDot);

        var tooltipPanel = new StackPanel();
        tooltipPanel.Children.Add(new TextBlock
        {
            Text = nearest.Point.Date.ToLocalTime().ToString("g", CultureInfo.CurrentCulture),
            FontSize = 10,
            Foreground = (Brush)FindResource("Brush.TextSecondary"),
        });
        tooltipPanel.Children.Add(new TextBlock
        {
            Text = $"{ReadingFormatter.FormatValue(nearest.Point.Value)} {_unit}",
            FontSize = 12,
            FontWeight = FontWeights.SemiBold,
        });
        _tooltip = new Border
        {
            Background = (Brush)FindResource("Brush.CardBackground"),
            BorderBrush = (Brush)FindResource("Brush.Border"),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(6),
            Padding = new Thickness(8, 6, 8, 6),
            Child = tooltipPanel,
        };
        Canvas.SetLeft(_tooltip, Math.Clamp(nearest.Screen.X - 50, 0, Math.Max(0, ChartCanvas.ActualWidth - 100)));
        Canvas.SetTop(_tooltip, 4);
        ChartCanvas.Children.Add(_tooltip);
    }

    private void ChartCanvas_MouseLeave(object sender, MouseEventArgs e) => RemoveCrosshair();

    private void RemoveCrosshair()
    {
        if (_crosshairLine != null) ChartCanvas.Children.Remove(_crosshairLine);
        if (_crosshairDot != null) ChartCanvas.Children.Remove(_crosshairDot);
        if (_tooltip != null) ChartCanvas.Children.Remove(_tooltip);
    }

    private void DoneButton_Click(object sender, RoutedEventArgs e) => Close();
}
