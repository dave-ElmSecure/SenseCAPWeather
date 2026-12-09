using System.Windows.Controls;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>Small colored pill — see SeverityBadge.xaml's doc comment.</summary>
public partial class SeverityBadge : UserControl
{
    public SeverityBadge()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
    }

    /// <summary>
    /// Sets this badge's text and color tier.
    /// </summary>
    /// <param name="text">The label text shown inside the pill (e.g. "Moderate").</param>
    /// <param name="severity">Determines the pill's background/text color.</param>
    public void Set(string text, Severity severity)
    {
        BadgeText.Text = text;
        var (backgroundKey, textKey) = severity switch
        {
            Severity.Good => ("Brush.Severity.Good", "Brush.Severity.GoodText"),
            Severity.Warning => ("Brush.Severity.Warning", "Brush.Severity.WarningText"),
            Severity.Serious => ("Brush.Severity.Serious", "Brush.Severity.SeriousText"),
            Severity.Critical => ("Brush.Severity.Critical", "Brush.Severity.CriticalText"),
            _ => throw new ArgumentOutOfRangeException(nameof(severity)),
        };
        Pill.SetResourceReference(Border.BackgroundProperty, backgroundKey);
        BadgeText.SetResourceReference(TextBlock.ForegroundProperty, textKey);
    }
}
