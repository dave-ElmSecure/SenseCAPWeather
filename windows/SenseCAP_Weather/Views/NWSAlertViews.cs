using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>
/// The dashboard's National Weather Service alert banners and their detail
/// window, built in code like <see cref="StationCards"/>. Mirrors
/// Views/NWSAlertViews.swift and the web dashboard's alert banners.
/// </summary>
public static class NWSAlertViews
{
    /// <summary>
    /// The banner colour for a severity — the same palette as the web
    /// dashboard (apache/cgi-bin/current_weather.py): purple, red, orange,
    /// yellow, grey from Extreme down to Unknown. Fixed colours, the same in
    /// light and dark themes, like the severity badges.
    /// </summary>
    /// <param name="severity">The alert's severity.</param>
    /// <returns>A frozen brush.</returns>
    public static Brush SeverityBrush(NWSAlertSeverity severity)
    {
        var color = severity switch
        {
            NWSAlertSeverity.Extreme => Color.FromRgb(0x8E, 0x24, 0xAA),
            NWSAlertSeverity.Severe => Color.FromRgb(0xD0, 0x3B, 0x3B),
            NWSAlertSeverity.Moderate => Color.FromRgb(0xEC, 0x83, 0x5A),
            NWSAlertSeverity.Minor => Color.FromRgb(0xFA, 0xB2, 0x19),
            _ => Color.FromRgb(0x8E, 0x8E, 0x93),
        };
        var brush = new SolidColorBrush(color);
        brush.Freeze();
        return brush;
    }

    /// <summary>Formats an alert's start or end time in the PC's zone, e.g. "Tue Dec 8, 10:00 PM".</summary>
    /// <param name="time">The time to format.</param>
    /// <returns>Weekday, month, day and short time in the current culture.</returns>
    public static string TimeText(DateTimeOffset time) =>
        time.ToLocalTime().ToString("ddd MMM d, ", CultureInfo.CurrentCulture) + time.ToLocalTime().ToString("t", CultureInfo.CurrentCulture);

    /// <summary>
    /// Fills <paramref name="panel"/> with one clickable banner per alert,
    /// then a grey note if the last check failed; leaves it empty and
    /// collapsed when there's nothing to show.
    /// </summary>
    /// <param name="panel">The dashboard's alerts panel; its children are replaced.</param>
    /// <param name="alerts">The alerts, most severe first.</param>
    /// <param name="errorMessage">Why the last check failed, or null — shown so a missing banner isn't mistaken for "no alerts".</param>
    /// <param name="owner">The window detail windows open over.</param>
    public static void Fill(Panel panel, IReadOnlyList<NWSAlert> alerts, string? errorMessage, Window? owner)
    {
        panel.Children.Clear();
        foreach (var alert in alerts)
        {
            panel.Children.Add(Banner(alert, owner));
        }
        if (errorMessage is not null)
        {
            var note = new TextBlock
            {
                Text = Loc.F("Couldn't check National Weather Service alerts: {0}", errorMessage),
                FontSize = 11,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 4, 0, 0),
            };
            note.SetResourceReference(TextBlock.ForegroundProperty, "Brush.TextSecondary");
            panel.Children.Add(note);
        }
        panel.Visibility = panel.Children.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    /// <summary>One alert as a banner: a severity-coloured left edge, the event name, and when it ends. Clicking opens <see cref="NWSAlertWindow"/>.</summary>
    /// <param name="alert">The alert to show.</param>
    /// <param name="owner">The window the detail window opens over.</param>
    /// <returns>The banner element.</returns>
    private static Border Banner(NWSAlert alert, Window? owner)
    {
        var brush = SeverityBrush(alert.Severity);
        var text = new StackPanel();
        text.Children.Add(new TextBlock { Text = "⚠ " + alert.Event, FontSize = 14, FontWeight = FontWeights.SemiBold });
        if (alert.Ends is { } ends)
        {
            var until = new TextBlock { Text = Loc.F("Until {0}", TimeText(ends)), FontSize = 11, Margin = new Thickness(0, 2, 0, 0) };
            until.SetResourceReference(TextBlock.ForegroundProperty, "Brush.TextSecondary");
            text.Children.Add(until);
        }
        var banner = new Border
        {
            Child = text,
            BorderBrush = brush,
            BorderThickness = new Thickness(6, 1, 1, 1),
            CornerRadius = new CornerRadius(8),
            Padding = new Thickness(12, 8, 12, 8),
            Margin = new Thickness(0, 6, 0, 0),
            Cursor = Cursors.Hand,
            ToolTip = Loc.T("Show the full National Weather Service alert"),
        };
        banner.SetResourceReference(Border.BackgroundProperty, "Brush.CardBackground");
        banner.MouseLeftButtonUp += (_, _) => new NWSAlertWindow(alert) { Owner = owner }.ShowDialog();
        System.Windows.Automation.AutomationProperties.SetName(banner, Loc.F("{0} alert: {1}", Loc.T(alert.Severity.ToString()), alert.Event));
        return banner;
    }
}

/// <summary>
/// The full text of one alert — headline, times, area, description, what to
/// do, and the issuing office — in a scrollable dialog. The Windows
/// counterpart of NWSAlertDetailView in Views/NWSAlertViews.swift.
/// </summary>
public sealed class NWSAlertWindow : Window
{
    /// <param name="alert">The alert to show.</param>
    public NWSAlertWindow(NWSAlert alert)
    {
        Title = alert.Event;
        Width = 560;
        Height = 560;
        MinWidth = 400;
        MinHeight = 320;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        SetResourceReference(BackgroundProperty, "Brush.WindowBackground");

        var body = new StackPanel { Margin = new Thickness(20) };
        body.Children.Add(new TextBlock
        {
            Text = alert.Severity.ToString(),
            FontSize = 11,
            FontWeight = FontWeights.SemiBold,
            Foreground = NWSAlertViews.SeverityBrush(alert.Severity),
        });
        body.Children.Add(new TextBlock { Text = alert.Event, FontSize = 18, FontWeight = FontWeights.Bold, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 0, 8) });
        if (alert.Headline.Length > 0)
        {
            body.Children.Add(Paragraph(alert.Headline, FontWeights.SemiBold));
        }
        if (alert.Starts is { } starts)
        {
            body.Children.Add(Secondary(Loc.F("From {0}", NWSAlertViews.TimeText(starts))));
        }
        if (alert.Ends is { } ends)
        {
            body.Children.Add(Secondary(Loc.F("Until {0}", NWSAlertViews.TimeText(ends))));
        }
        if (alert.Area.Length > 0)
        {
            body.Children.Add(Secondary(Loc.F("Area: {0}", alert.Area)));
        }
        AddParagraphs(body, alert.Description);
        if (alert.Instruction.Length > 0)
        {
            body.Children.Add(new TextBlock { Text = Loc.T("What to do"), FontSize = 14, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 12, 0, 0) });
            AddParagraphs(body, alert.Instruction);
        }
        if (alert.Sender.Length > 0)
        {
            var sender = Secondary(Loc.F("Issued by {0}", alert.Sender));
            sender.Margin = new Thickness(0, 12, 0, 0);
            body.Children.Add(sender);
        }

        var done = new Button { Content = Loc.T("Done"), Width = 100, Margin = new Thickness(0, 0, 20, 16), HorizontalAlignment = HorizontalAlignment.Right, IsDefault = true, IsCancel = true };
        done.SetResourceReference(StyleProperty, "PrimaryButton");
        done.Click += (_, _) => Close();
        var dock = new DockPanel();
        DockPanel.SetDock(done, Dock.Bottom);
        dock.Children.Add(done);
        dock.Children.Add(new ScrollViewer { Content = body, VerticalScrollBarVisibility = ScrollBarVisibility.Auto });
        Content = dock;
    }

    /// <summary>A wrapped body paragraph.</summary>
    private static TextBlock Paragraph(string text, FontWeight weight) =>
        new() { Text = text, FontSize = 13, FontWeight = weight, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 8, 0, 0) };

    /// <summary>A wrapped grey line (times, area, issuer).</summary>
    private static TextBlock Secondary(string text)
    {
        var block = new TextBlock { Text = text, FontSize = 12, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 0, 0) };
        block.SetResourceReference(TextBlock.ForegroundProperty, "Brush.TextSecondary");
        return block;
    }

    /// <summary>Adds one paragraph per "\n\n"-separated block of <see cref="NWSAlert.Reflow"/> output.</summary>
    private static void AddParagraphs(Panel panel, string text)
    {
        if (text.Length == 0)
        {
            return;
        }
        foreach (var paragraph in text.Split("\n\n"))
        {
            panel.Children.Add(Paragraph(paragraph, FontWeights.Normal));
        }
    }
}
