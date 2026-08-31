namespace SenseCAP_Weather.Models;

/// <summary>
/// The four status-severity levels shared by every risk-tier badge in this
/// app (UV Index, Air Quality) — matches the badge palette (good/warning/
/// serious/critical) in apache/cgi-bin/current_weather.py. Kept as a plain
/// enum (no WPF/System.Windows.Media import) — Views/SeverityBadge.xaml.cs
/// maps it to a brush.
/// </summary>
public enum Severity
{
    /// <summary>Lowest-risk tier (e.g. UV Index "Low", AQI "Good") — rendered in the badge's "good" color.</summary>
    Good,
    /// <summary>Elevated but not yet concerning (e.g. UV Index "Moderate", AQI "Moderate") — rendered in the badge's "warning" color.</summary>
    Warning,
    /// <summary>Meaningfully elevated risk (e.g. UV Index "High", AQI "Unhealthy for Sensitive Groups") — rendered in the badge's "serious" color.</summary>
    Serious,
    /// <summary>Highest-risk tier (e.g. UV Index "Very High"/"Extreme", AQI "Unhealthy" and worse) — rendered in the badge's "critical" color.</summary>
    Critical,
}
