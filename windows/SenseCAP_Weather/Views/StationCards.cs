using System.Globalization;
using System.Net.Http;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>
/// The station cards under the dashboard tiles — Sun &amp; Moon, Derived,
/// Records, Wind Rose and Radar — built in code, since each is a titled
/// column of label/value rows (plus a drawing). Mirrors
/// apache/cgi-bin/_dashboard_cards.py and Views/StationCards.swift /
/// Views/RadarCard.swift.
/// </summary>
public static class StationCards
{
    /// <summary>Width of every card, device-independent pixels.</summary>
    public const double CardWidth = 352;

    /// <summary>An empty card with a title; content goes in the returned panel.</summary>
    /// <param name="title">The card's English title; it's shown translated (see <see cref="Loc.T"/>).</param>
    public static (Border Card, StackPanel Content) Card(string title)
    {
        var content = new StackPanel();
        content.Children.Add(new TextBlock { Text = Loc.T(title), FontSize = 15, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 0, 8) });
        var card = new Border { Child = content, Width = CardWidth, Margin = new Thickness(6) };
        card.SetResourceReference(FrameworkElement.StyleProperty, "CardBorder");
        return (card, content);
    }

    /// <summary>One label/value row.</summary>
    /// <param name="panel">The card content to add the row to.</param>
    /// <param name="label">The row's label: English text with a translation (shown translated), or text that's already translated (shown as is).</param>
    /// <param name="value">The row's value, already formatted.</param>
    public static void Row(StackPanel panel, string label, string value)
    {
        label = Loc.T(label);
        var grid = new Grid { Margin = new Thickness(0, 2, 0, 2) };
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        var l = new TextBlock { Text = label, FontSize = 12 };
        l.SetResourceReference(TextBlock.ForegroundProperty, "Brush.TextSecondary");
        var v = new TextBlock { Text = value, FontSize = 12, FontWeight = FontWeights.SemiBold, TextAlignment = TextAlignment.Right };
        Grid.SetColumn(v, 1);
        grid.Children.Add(l);
        grid.Children.Add(v);
        panel.Children.Add(grid);
    }

    /// <summary>A small grey note line.</summary>
    public static void Note(StackPanel panel, string text)
    {
        var t = new TextBlock { Text = text, FontSize = 11, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 0) };
        t.SetResourceReference(TextBlock.ForegroundProperty, "Brush.TextTertiary");
        panel.Children.Add(t);
    }

    /// <summary>A local time, e.g. "7:34 AM", or "—".</summary>
    public static string Time(DateTimeOffset? moment) =>
        moment is { } m ? m.ToLocalTime().ToString("t", CultureInfo.CurrentCulture) : "—";

    /// <summary>A temperature in the user's unit, one decimal, e.g. "64.2 °F".</summary>
    public static string Temperature(double celsius, UnitPreferences units) =>
        $"{units.Temperature.Convert(celsius).ToString("0.#", CultureInfo.InvariantCulture)} {units.Temperature.Symbol()}";

    /// <summary>A speed in the user's unit, e.g. "12.3 kn".</summary>
    public static string Speed(double metersPerSecond, UnitPreferences units) =>
        $"{units.Speed.Convert(metersPerSecond).ToString("0.#", CultureInfo.InvariantCulture)} {units.Speed.Symbol()}";

    /// <summary>Rain in millimetres, one decimal — the unit every rain figure in the app uses (SenseCAP's own).</summary>
    public static string Rain(double millimetres) => $"{millimetres.ToString("0.0", CultureInfo.InvariantCulture)} mm";

    /// <summary>Degree days in the user's temperature unit (°F·d use the 65 °F base; °C·d scale by 9/5 back).</summary>
    public static string DegreeDays(double celsiusDays, UnitPreferences units) =>
        units.Temperature == TemperatureUnit.Fahrenheit
            ? $"{(celsiusDays * 9 / 5).ToString("0.#", CultureInfo.InvariantCulture)} °F·d"
            : $"{celsiusDays.ToString("0.#", CultureInfo.InvariantCulture)} °C·d";

    /// <summary>"Jun 3, 2026" from a "yyyy-MM-dd" key.</summary>
    public static string Day(string key) =>
        DateTime.TryParseExact(key, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var d)
            ? d.ToString("MMM d, yyyy", CultureInfo.CurrentCulture) : key;

    /// <summary>The Sun &amp; Moon card.</summary>
    public static Border SunMoon(Astronomy.DaySummary s)
    {
        var (card, panel) = Card("Sun & Moon");
        Row(panel, "Sunrise", s.Sun.UpAllDay ? Loc.T("Up all day") : s.Sun.DownAllDay ? Loc.T("Down all day") : Time(s.Sun.Rise));
        Row(panel, "Sunset", s.Sun.UpAllDay || s.Sun.DownAllDay ? "—" : Time(s.Sun.Set));
        if (s.DayLengthSeconds is { } len)
        {
            var span = TimeSpan.FromSeconds(len);
            Row(panel, "Day length", Loc.F("{0} h {1} min", (int)span.TotalHours, span.Minutes));
        }
        Row(panel, "Moonrise", s.Moon.UpAllDay ? Loc.T("Up all day") : s.Moon.DownAllDay ? Loc.T("Down all day") : Time(s.Moon.Rise));
        Row(panel, "Moonset", s.Moon.UpAllDay || s.Moon.DownAllDay ? "—" : Time(s.Moon.Set));
        var phase = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 8, 0, 0) };
        phase.Children.Add(MoonDrawing(s.Phase, 34));
        var phaseText = new TextBlock
        {
            Text = Loc.F("{0}, {1}% lit", s.Phase.Name, Math.Round(s.Phase.Illumination * 100)),
            FontSize = 12, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(10, 0, 0, 0),
        };
        phase.Children.Add(phaseText);
        panel.Children.Add(phase);
        Row(panel, "Next full moon", s.NextFull.ToLocalTime().ToString("MMM d", CultureInfo.CurrentCulture));
        Row(panel, "Next new moon", s.NextNew.ToLocalTime().ToString("MMM d", CultureInfo.CurrentCulture));
        return card;
    }

    /// <summary>The moon disc with its lit part — same geometry as moon_svg(): a semicircle on the lit side plus a terminator half-ellipse.</summary>
    /// <param name="phase">The phase to draw.</param>
    /// <param name="size">Diameter, pixels.</param>
    public static FrameworkElement MoonDrawing(Astronomy.MoonPhase phase, double size)
    {
        var r = size / 2;
        var canvas = new Canvas { Width = size, Height = size };
        var dark = new Ellipse { Width = size, Height = size, Fill = new SolidColorBrush(Color.FromRgb(0x44, 0x48, 0x55)) };
        canvas.Children.Add(dark);
        // Terminator half-width: cos(elongation) × r, so +r at new, 0 at quarter, −r at full.
        var k = Math.Cos(phase.Elongation * Math.PI / 180) * r;
        var litRight = phase.Waxing;
        var figure = new PathFigure { StartPoint = new Point(r, 0), IsClosed = true };
        figure.Segments.Add(new ArcSegment(new Point(r, size), new Size(r, r), 0, false,
                                           litRight ? SweepDirection.Clockwise : SweepDirection.Counterclockwise, true));
        // k > 0 (crescent): the terminator curves out on the lit side, leaving a sliver.
        var terminatorOnLitSide = k > 0;
        figure.Segments.Add(new ArcSegment(new Point(r, 0), new Size(Math.Max(Math.Abs(k), 0.01), r), 0, false,
                                           litRight == terminatorOnLitSide ? SweepDirection.Counterclockwise : SweepDirection.Clockwise, true));
        canvas.Children.Add(new Path
        {
            Data = new PathGeometry([figure]),
            Fill = new SolidColorBrush(Color.FromRgb(0xF2, 0xEE, 0xD8)),
        });
        return canvas;
    }

    /// <summary>The Derived card: heat index and wind chill (when defined), today's degree days and ET₀, and month-to-date degree days.</summary>
    /// <param name="airC">Latest air temperature, °C.</param>
    /// <param name="humidity">Latest relative humidity, %.</param>
    /// <param name="wind">Latest wind speed, m/s.</param>
    /// <param name="today">Today's 24-hour air temperature range, °C, or null.</param>
    /// <param name="latitude">Station latitude for ET₀, or null.</param>
    /// <param name="records">For month-to-date degree days, or null.</param>
    /// <param name="units">Display units.</param>
    /// <param name="now">For the day of year.</param>
    /// <returns>The card, or null if there's nothing to show.</returns>
    public static Border? Derived(double? airC, double? humidity, double? wind, ValueRange? today, double? latitude,
                                  StationRecords? records, UnitPreferences units, DateTimeOffset now)
    {
        var (card, panel) = Card("Derived");
        var any = false;
        if (DerivedValues.HeatIndexC(airC, humidity) is { } hi)
        {
            Row(panel, "Heat index", Temperature(hi, units));
            any = true;
        }
        if (DerivedValues.WindChillC(airC, wind) is { } wc)
        {
            Row(panel, "Wind chill", Temperature(wc, units));
            any = true;
        }
        if (today is { } range)
        {
            var (heating, cooling) = DerivedValues.DegreeDays(range.Min, range.Max);
            Row(panel, "Heat / cool deg. days (24h)", $"{DegreeDays(heating, units)} / {DegreeDays(cooling, units)}");
            if (latitude is { } lat)
            {
                var et0 = DerivedValues.HargreavesET0(range.Min, range.Max, lat, now.ToLocalTime().DayOfYear);
                Row(panel, "Evapotranspiration (ET₀)", Loc.F("{0} mm/day", et0.ToString("0.0", CultureInfo.InvariantCulture)));
            }
            any = true;
        }
        if (records is { DayCount: > 0 } r)
        {
            Row(panel, "Heat / cool deg. days (month)", $"{DegreeDays(r.MonthHeating, units)} / {DegreeDays(r.MonthCooling, units)}");
            any = true;
        }
        if (!any)
        {
            return null;
        }
        Note(panel, Loc.T("Degree days use a 65 °F base; ET₀ is the Hargreaves estimate from the day's temperature range."));
        return card;
    }

    /// <summary>The Records card, or null before any day is summarized.</summary>
    public static Border? Records(StationRecords records, UnitPreferences units)
    {
        if (records.DayCount == 0)
        {
            return null;
        }
        var (card, panel) = Card("Records");
        if (records.High is { } high) Row(panel, Loc.F("Highest ({0})", Day(high.Day)), Temperature(high.Value, units));
        if (records.Low is { } low) Row(panel, Loc.F("Lowest ({0})", Day(low.Day)), Temperature(low.Value, units));
        if (records.Gust is { } gust) Row(panel, Loc.F("Strongest gust ({0})", Day(gust.Day)), Speed(gust.Value, units));
        if (records.Wettest is { } wet) Row(panel, Loc.F("Wettest day ({0})", Day(wet.Day)), Rain(wet.Value));
        Note(panel, records.Since is { } since
            ? Loc.F(records.DayCount == 1 ? "Across {0} day since {1}, kept on this PC." : "Across {0} days since {1}, kept on this PC.",
                    records.DayCount, Day(since))
            : Loc.T("Kept on this PC."));
        return card;
    }

    /// <summary>Speed band colours, light blue to deep purple, calm excluded.</summary>
    public static readonly Color[] BandColors =
    [
        Color.FromRgb(0x9E, 0xCA, 0xE1), Color.FromRgb(0x42, 0x92, 0xC6), Color.FromRgb(0x21, 0x71, 0xB5),
        Color.FromRgb(0x6A, 0x51, 0xA3), Color.FromRgb(0x3F, 0x00, 0x7D),
    ];

    /// <summary>Speed band labels in the user's unit, e.g. "1–4 kn", "≥ 16 kn".</summary>
    public static string[] BandLabels(UnitPreferences units)
    {
        var edges = WindRose.SpeedBandsMPS.Select(e => units.Speed.Convert(e).ToString("0", CultureInfo.InvariantCulture)).ToArray();
        return edges.Select((e, i) => i + 1 < edges.Length ? $"{e}–{edges[i + 1]} {units.Speed.Symbol()}" : $"≥ {e} {units.Speed.Symbol()}").ToArray();
    }

    /// <summary>The rose drawing, legend and prevailing/calm rows for one binned rose, added to <paramref name="panel"/>; just a note when it has no readings.</summary>
    /// <param name="panel">Where to add them.</param>
    /// <param name="rose">The binned wind.</param>
    /// <param name="units">The user's units (for the legend).</param>
    /// <param name="spanName">The window's name for the "no readings" note, e.g. "7 days".</param>
    public static void AddWindRose(StackPanel panel, WindRose rose, UnitPreferences units, string spanName)
    {
        if (rose.Total == 0)
        {
            Note(panel, Loc.F("No wind readings in the last {0}.", spanName));
            return;
        }
        const double size = 240;
        var c = size / 2;
        var radius = c - 16;
        var canvas = new Canvas { Width = size, Height = size, HorizontalAlignment = HorizontalAlignment.Center };
        var grid = new SolidColorBrush(Color.FromArgb(0x55, 0x88, 0x88, 0x88));
        foreach (var f in new[] { 0.25, 0.5, 0.75, 1.0 })
        {
            var ring = new Ellipse { Width = 2 * radius * f, Height = 2 * radius * f, Stroke = grid, StrokeThickness = 1 };
            Canvas.SetLeft(ring, c - radius * f);
            Canvas.SetTop(ring, c - radius * f);
            canvas.Children.Add(ring);
        }
        var max = Math.Max(1, rose.Sectors.Max(s => s.Sum()));
        const double half = 360.0 / WindRose.SectorCount / 2 * 0.85;
        for (var sector = 0; sector < WindRose.SectorCount; sector++)
        {
            var centre = sector * 360.0 / WindRose.SectorCount;
            double inner = 0, cumulative = 0;
            for (var band = 0; band < WindRose.SpeedBandsMPS.Length; band++)
            {
                cumulative += rose.Sectors[sector][band];
                var outer = radius * cumulative / max;
                if (outer > inner)
                {
                    canvas.Children.Add(new Path { Data = Wedge(c, centre - half, centre + half, inner, outer), Fill = new SolidColorBrush(BandColors[band]) });
                }
                inner = outer;
            }
        }
        foreach (var (label, angle) in new[] { ("N", 0.0), ("E", 90.0), ("S", 180.0), ("W", 270.0) })
        {
            var t = new TextBlock { Text = MeasurementInfo.LocalizedCompassPoint(label), FontSize = 11, Width = 16, TextAlignment = TextAlignment.Center };
            t.SetResourceReference(TextBlock.ForegroundProperty, "Brush.TextSecondary");
            var a = angle * Math.PI / 180;
            Canvas.SetLeft(t, c + (radius + 9) * Math.Sin(a) - 8);
            Canvas.SetTop(t, c - (radius + 9) * Math.Cos(a) - 8);
            canvas.Children.Add(t);
        }
        panel.Children.Add(canvas);
        var legend = new WrapPanel { Margin = new Thickness(0, 6, 0, 0) };
        var labels = BandLabels(units);
        for (var i = 0; i < labels.Length; i++)
        {
            legend.Children.Add(new Rectangle { Width = 10, Height = 10, Fill = new SolidColorBrush(BandColors[i]), Margin = new Thickness(0, 0, 4, 0) });
            legend.Children.Add(new TextBlock { Text = labels[i], FontSize = 11, Margin = new Thickness(0, 0, 10, 0) });
        }
        panel.Children.Add(legend);
        Row(panel, "Prevailing", rose.PrevailingSector is { } prevailing
            ? Loc.F("From {0}", MeasurementInfo.LocalizedCompassPoint(WindRose.SectorNames[prevailing]))
            : Loc.T("Calm"));
        Row(panel, "Calm", $"{Math.Round(100.0 * rose.Calm / rose.Total)}%");
    }

    /// <summary>An annular wedge between compass bearings (degrees clockwise from north) and radii, centred at (c, c).</summary>
    private static Geometry Wedge(double c, double fromDeg, double toDeg, double inner, double outer)
    {
        Point At(double deg, double r) => new(c + r * Math.Sin(deg * Math.PI / 180), c - r * Math.Cos(deg * Math.PI / 180));
        var figure = new PathFigure { StartPoint = At(fromDeg, inner), IsClosed = true };
        figure.Segments.Add(new LineSegment(At(fromDeg, outer), true));
        figure.Segments.Add(new ArcSegment(At(toDeg, outer), new Size(outer, outer), 0, false, SweepDirection.Clockwise, true));
        figure.Segments.Add(new LineSegment(At(toDeg, inner), true));
        if (inner > 0)
        {
            figure.Segments.Add(new ArcSegment(At(fromDeg, inner), new Size(inner, inner), 0, false, SweepDirection.Counterclockwise, true));
        }
        return new PathGeometry([figure]);
    }
}

/// <summary>
/// The Wind Rose card, with a 24 Hours / 1 Week / 1 Month picker. The
/// 24-hour rose comes from the dashboard's own daily fetch (passed in on
/// every refresh through <see cref="UpdateAsync"/>); the longer ranges are
/// fetched here on demand through <see cref="SenseCAPClient.FetchWindRoseAsync"/>
/// and reused for <see cref="RefetchAfter"/>. The pick is remembered in
/// <see cref="AppSettings.WindRoseRange"/>. Kept across dashboard rebuilds
/// (like the radar) so its fetched roses and picked range survive them.
/// Mirrors the iOS/macOS <c>WindRoseCard</c> and the web page's picker.
/// </summary>
public sealed class WindRoseCard : Border
{
    /// <summary>A fetched longer-range rose is reused for this long before re-picking the range fetches it again.</summary>
    public static readonly TimeSpan RefetchAfter = TimeSpan.FromMinutes(10);

    /// <summary>Makes a client from the current credentials, or null without them.</summary>
    private readonly Func<SenseCAPClient?> _client;
    /// <summary>Where the rose (or a note) is drawn, below the picker.</summary>
    private readonly StackPanel _body = new();
    /// <summary>Fetched 7-day/30-day roses and when each was fetched.</summary>
    private readonly Dictionary<HistoryRange, (WindRose Rose, DateTimeOffset At)> _fetched = [];
    /// <summary>The last 24 hours' rose, or null before the first refresh.</summary>
    private WindRose? _dayRose;
    /// <summary>The user's units at the last <see cref="UpdateAsync"/>.</summary>
    private UnitPreferences _units = AppSettings.Instance.UnitPreferences;
    /// <summary>Counts fetches, so a slow one finishing after a newer pick is ignored.</summary>
    private int _request;

    /// <param name="client">Makes a SenseCAP client from the current credentials (null without them).</param>
    public WindRoseCard(Func<SenseCAPClient?> client)
    {
        _client = client;
        Width = StationCards.CardWidth;
        Margin = new Thickness(6);
        SetResourceReference(StyleProperty, "CardBorder");
        var panel = new StackPanel();
        panel.Children.Add(new TextBlock { Text = Loc.T("Wind Rose"), FontSize = 15, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 0, 8) });
        var picker = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 0, 0, 8) };
        // A per-card group name, so this picker never unchecks another window's.
        var group = "WindRoseRange" + GetHashCode().ToString(CultureInfo.InvariantCulture);
        foreach (var range in HistoryRangeExtensions.All)
        {
            var button = new RadioButton { Content = range.Label(), GroupName = group, IsChecked = range == AppSettings.Instance.WindRoseRange };
            button.SetResourceReference(StyleProperty, "SegmentToggle");
            button.Checked += async (_, _) =>
            {
                AppSettings.Instance.WindRoseRange = range;
                await ShowAsync();
            };
            picker.Children.Add(button);
        }
        panel.Children.Add(picker);
        panel.Children.Add(_body);
        Child = panel;
    }

    /// <summary>The window's name in "No wind readings in the last …".</summary>
    private static string SpanName(HistoryRange range) => range switch
    {
        HistoryRange.Week => Loc.T("7 days"),
        HistoryRange.Month => Loc.T("30 days"),
        _ => Loc.T("24 hours"),
    };

    /// <summary>Takes the dashboard's latest 24-hour rose and units, and redraws.</summary>
    /// <param name="dayRose">The last 24 hours' rose, or null if that fetch hasn't succeeded yet.</param>
    /// <param name="units">The user's current units.</param>
    public async Task UpdateAsync(WindRose? dayRose, UnitPreferences units)
    {
        _dayRose = dayRose;
        _units = units;
        await ShowAsync();
    }

    /// <summary>Draws the picked range's rose: at once if it's the 24-hour one or a recent cached copy, otherwise after fetching it (a stale copy stays on screen, dimmed, meanwhile, and is kept if the fetch fails).</summary>
    private async Task ShowAsync()
    {
        var range = AppSettings.Instance.WindRoseRange;
        var mine = ++_request;
        if (range == HistoryRange.Day)
        {
            Draw(_dayRose, range, null);
            return;
        }
        var cached = _fetched.TryGetValue(range, out var entry) ? entry.Rose : null;
        if (cached != null && DateTimeOffset.Now - entry.At < RefetchAfter)
        {
            Draw(cached, range, null);
            return;
        }
        if (_client() is not { } client)
        {
            Draw(cached, range, Loc.T("Couldn’t load that range: no SenseCAP credentials."));
            return;
        }
        Draw(cached, range, null);
        _body.Opacity = 0.5;
        try
        {
            var rose = await client.FetchWindRoseAsync(range);
            _fetched[range] = (rose, DateTimeOffset.Now);
            if (mine == _request)
            {
                Draw(rose, range, null);
            }
        }
        catch (Exception)
        {
            if (mine == _request && cached == null)
            {
                Draw(null, range, Loc.F("Couldn’t load the last {0} right now.", SpanName(range)));
            }
        }
        finally
        {
            if (mine == _request)
            {
                _body.Opacity = 1;
            }
        }
    }

    /// <summary>Replaces the body with a rose, a note, or "Loading…".</summary>
    /// <param name="rose">The rose to draw, or null if there's none yet.</param>
    /// <param name="range">Its range, for the "no readings" note.</param>
    /// <param name="error">A note to show instead, or null.</param>
    private void Draw(WindRose? rose, HistoryRange range, string? error)
    {
        _body.Children.Clear();
        if (error != null)
        {
            StationCards.Note(_body, error);
        }
        else if (rose == null)
        {
            StationCards.Note(_body, Loc.T("Loading…"));
        }
        else
        {
            StationCards.AddWindRose(_body, rose, _units, SpanName(range));
        }
    }
}

/// <summary>
/// The Radar card: RainViewer's past ~2 hours of radar frames, animated over
/// OpenStreetMap tiles centred on the station. WPF has no map control and the
/// app takes no third-party packages (so no WebView2/Leaflet), so this draws a
/// fixed 3×2 grid of 256 px Web Mercator tiles at zoom
/// <see cref="Zoom"/> itself, with one radar layer per frame on top.
/// Every frame's layer is filled before it joins the animation, and the
/// player only steps onto filled frames, so it never shows a half-drawn or
/// blank one. The frame list is reloaded every <see cref="ReloadInterval"/>:
/// RainViewer drops frames older than about 2 hours, so a list fetched once
/// would eventually point at expired tiles. Mirrors the iOS/web fix.
/// </summary>
public sealed class RadarCard : Border
{
    /// <summary>Map zoom: about 1,500 km across, matching the other platforms' initial view; within RainViewer's limit.</summary>
    public const int Zoom = 6;

    /// <summary>Visible map size, pixels.</summary>
    public const double MapWidth = 320, MapHeight = 240;

    /// <summary>Animation step, matching the web page.</summary>
    public static readonly TimeSpan FrameInterval = TimeSpan.FromMilliseconds(700);

    /// <summary>How often the frame list is reloaded (RainViewer adds a frame every 10 minutes).</summary>
    public static readonly TimeSpan ReloadInterval = TimeSpan.FromMinutes(10);

    /// <summary>Identifies this app to OpenStreetMap's tile servers, as their usage policy requires.</summary>
    private const string UserAgent = "SenseCAP_WeatherApp-Windows/1.0 (self-hosted personal weather dashboard)";

    /// <summary>One radar frame's layer and whether its tiles are in.</summary>
    private sealed class FrameLayer(RainViewerClient.Frame frame, Canvas layer)
    {
        /// <summary>The frame.</summary>
        public RainViewerClient.Frame Frame { get; } = frame;
        /// <summary>Its tile images, hidden unless current.</summary>
        public Canvas Layer { get; } = layer;
        /// <summary>True once its fill finished with at least one tile.</summary>
        public bool Ready { get; set; }
    }

    private readonly double _latitude, _longitude;
    private readonly Canvas _map = new() { Width = MapWidth, Height = MapHeight, ClipToBounds = true };
    private readonly TextBlock _time = new() { FontSize = 12, HorizontalAlignment = HorizontalAlignment.Right };
    private readonly Button _play = new() { Content = Loc.T("Pause"), Padding = new Thickness(10, 2, 10, 2) };
    private readonly DispatcherTimer _timer = new() { Interval = FrameInterval };
    private readonly DispatcherTimer _reloadTimer = new() { Interval = ReloadInterval };
    /// <summary>Frames in order, oldest first.</summary>
    private List<FrameLayer> _frames = [];
    /// <summary>The frame on screen, or null before any is ready.</summary>
    private FrameLayer? _current;
    /// <summary>Whether the base map and pin have been added.</summary>
    private bool _built;
    /// <summary>Whether the frames are cycling (the Play/Pause state).</summary>
    private bool _playing = true;

    /// <param name="latitude">Station latitude.</param>
    /// <param name="longitude">Station longitude.</param>
    public RadarCard(double latitude, double longitude)
    {
        _latitude = latitude;
        _longitude = longitude;
        Width = StationCards.CardWidth;
        Margin = new Thickness(6);
        SetResourceReference(StyleProperty, "CardBorder");
        var panel = new StackPanel();
        panel.Children.Add(new TextBlock { Text = Loc.T("Radar"), FontSize = 15, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 0, 8) });
        var bar = new DockPanel { Margin = new Thickness(0, 0, 0, 6) };
        DockPanel.SetDock(_play, Dock.Left);
        bar.Children.Add(_play);
        bar.Children.Add(_time);
        panel.Children.Add(bar);
        panel.Children.Add(new Border { Child = _map, CornerRadius = new CornerRadius(8), ClipToBounds = true });
        var credit = new TextBlock { Text = Loc.T("Weather data by RainViewer · Map © OpenStreetMap contributors"), FontSize = 10, Margin = new Thickness(0, 4, 0, 0), TextWrapping = TextWrapping.Wrap };
        credit.SetResourceReference(TextBlock.ForegroundProperty, "Brush.TextTertiary");
        panel.Children.Add(credit);
        Child = panel;
        _play.Click += (_, _) => SetPlaying(!_playing);
        _timer.Tick += (_, _) => Step();
        _reloadTimer.Tick += async (_, _) => await ReloadAsync();
        Loaded += async (_, _) => await StartAsync();
        Unloaded += (_, _) =>
        {
            _timer.Stop();
            _reloadTimer.Stop();
        };
    }

    /// <summary>The pixel offset of the tile grid so the station sits at the map's centre, and the top-left tile.</summary>
    private (int TileX, int TileY, double OffsetX, double OffsetY) Layout()
    {
        var (x, y) = RainViewerClient.TileCoordinates(_latitude, _longitude, Zoom);
        var px = x * 256 - MapWidth / 2;
        var py = y * 256 - MapHeight / 2;
        var tx = (int)Math.Floor(px / 256);
        var ty = (int)Math.Floor(py / 256);
        return (tx, ty, tx * 256 - px, ty * 256 - py);
    }

    /// <summary>Downloads one tile as a frozen bitmap, or null on failure.</summary>
    private static async Task<BitmapImage?> TileAsync(Uri uri)
    {
        try
        {
            using var request = new HttpRequestMessage(HttpMethod.Get, uri);
            request.Headers.UserAgent.ParseAdd(UserAgent);
            using var response = await SharedHttpClient.Instance.SendAsync(request);
            if (!response.IsSuccessStatusCode)
            {
                return null;
            }
            var bytes = await response.Content.ReadAsByteArrayAsync();
            var image = new BitmapImage();
            image.BeginInit();
            image.CacheOption = BitmapCacheOption.OnLoad;
            image.StreamSource = new System.IO.MemoryStream(bytes);
            image.EndInit();
            image.Freeze();
            return image;
        }
        catch (Exception)
        {
            return null;
        }
    }

    /// <summary>Fills a layer with a 3×2 grid of tiles from <paramref name="url"/>(x, y).</summary>
    /// <returns>How many tiles loaded.</returns>
    private async Task<int> FillAsync(Canvas layer, Func<int, int, Uri> url)
    {
        var (tx, ty, ox, oy) = Layout();
        var n = 1 << Zoom;
        var tasks = new List<Task<(BitmapImage? Bitmap, double Left, double Top)>>();
        for (var dx = 0; dx < 3; dx++)
        {
            for (var dy = 0; dy < 2; dy++)
            {
                var x = ((tx + dx) % n + n) % n;
                var y = ty + dy;
                if (y < 0 || y >= n)
                {
                    continue;
                }
                var left = ox + dx * 256;
                var top = oy + dy * 256;
                var uri = url(x, y);
                tasks.Add(Task.Run(async () => (await TileAsync(uri), left, top)));
            }
        }
        // Awaited on the UI thread, so the images are added here directly.
        var loaded = 0;
        foreach (var (bitmap, left, top) in await Task.WhenAll(tasks))
        {
            if (bitmap == null)
            {
                continue;
            }
            var image = new Image { Source = bitmap, Width = 256, Height = 256 };
            Canvas.SetLeft(image, left);
            Canvas.SetTop(image, top);
            layer.Children.Add(image);
            loaded++;
        }
        return loaded;
    }

    /// <summary>On first show, builds the base map and loads the frames; afterwards just resumes the timers.</summary>
    private async Task StartAsync()
    {
        _reloadTimer.Start();
        if (_playing)
        {
            _timer.Start();
        }
        if (_built)
        {
            return;
        }
        _built = true;
        var basemap = new Canvas();
        _map.Children.Add(basemap);
        _ = FillAsync(basemap, (x, y) => new Uri($"https://tile.openstreetmap.org/{Zoom}/{x}/{y}.png"));
        var pin = new Ellipse { Width = 10, Height = 10, Fill = Brushes.Red, Stroke = Brushes.White, StrokeThickness = 2 };
        Canvas.SetLeft(pin, MapWidth / 2 - 5);
        Canvas.SetTop(pin, MapHeight / 2 - 5);
        Panel.SetZIndex(pin, 10);
        _map.Children.Add(pin);
        await ReloadAsync();
    }

    /// <summary>Fetches the frame list, drops expired frames, and adds and fills new ones (each joins the animation once filled). A failed reload keeps what's on screen; only a failure with nothing loaded yet shows the "unavailable" note.</summary>
    private async Task ReloadAsync()
    {
        RainViewerClient.Maps maps;
        try
        {
            maps = await new RainViewerClient().FetchMapsAsync();
        }
        catch (Exception)
        {
            if (_frames.Count == 0)
            {
                _time.Text = Loc.T("Radar unavailable right now.");
            }
            return;
        }
        var existing = _frames.ToDictionary(f => f.Frame.Path);
        var next = new List<FrameLayer>();
        var added = new List<FrameLayer>();
        foreach (var frame in maps.Past)
        {
            if (existing.Remove(frame.Path, out var kept))
            {
                next.Add(kept);
                continue;
            }
            var layer = new Canvas { Opacity = 0.7, Visibility = Visibility.Collapsed };
            _map.Children.Add(layer);
            var entry = new FrameLayer(frame, layer);
            next.Add(entry);
            added.Add(entry);
        }
        foreach (var gone in existing.Values)
        {
            _map.Children.Remove(gone.Layer);
            if (ReferenceEquals(gone, _current))
            {
                _current = null;
            }
        }
        _frames = next;
        await Task.WhenAll(added.Select(async entry =>
        {
            var loaded = await FillAsync(entry.Layer, (x, y) => RainViewerClient.TileUri(maps.Host, entry.Frame, Zoom, x, y));
            entry.Ready = loaded > 0;
            if (_current == null || !_playing)
            {
                ShowNewestReady();
            }
        }));
        if (_current == null && _frames.Count > 0 && !_frames.Any(f => f.Ready))
        {
            _time.Text = Loc.T("Radar unavailable right now.");
        }
    }

    /// <summary>Starts or stops cycling; paused shows the newest frame.</summary>
    private void SetPlaying(bool playing)
    {
        _playing = playing;
        _play.Content = playing ? Loc.T("Pause") : Loc.T("Play");
        if (playing)
        {
            _timer.Start();
        }
        else
        {
            _timer.Stop();
            ShowNewestReady();
        }
    }

    /// <summary>Shows the newest filled frame, if any.</summary>
    private void ShowNewestReady()
    {
        if (_frames.LastOrDefault(f => f.Ready) is { } newest)
        {
            Show(newest);
        }
    }

    /// <summary>Advances to the next filled frame, wrapping; stays put if none.</summary>
    private void Step()
    {
        if (_frames.Count == 0)
        {
            return;
        }
        var start = _current is { } current ? _frames.IndexOf(current) : _frames.Count - 1;
        for (var offset = 1; offset <= _frames.Count; offset++)
        {
            var candidate = _frames[((start < 0 ? _frames.Count - 1 : start) + offset) % _frames.Count];
            if (candidate.Ready)
            {
                Show(candidate);
                return;
            }
        }
    }

    /// <summary>Shows one frame and its scan time.</summary>
    private void Show(FrameLayer frame)
    {
        if (_current != null)
        {
            _current.Layer.Visibility = Visibility.Collapsed;
        }
        _current = frame;
        frame.Layer.Visibility = Visibility.Visible;
        _time.Text = StationCards.Time(DateTimeOffset.FromUnixTimeSeconds(frame.Frame.Time));
    }
}
