using System.Windows;
using System.Windows.Media;
using Microsoft.Win32;
using SenseCAP_Weather.Models;

namespace SenseCAP_Weather.Support;

/// <summary>
/// Applies <see cref="AppSettings.Theme"/> by replacing a fixed set of
/// brush entries in <see cref="Application.Resources"/> with fresh
/// <see cref="SolidColorBrush"/> instances in the new theme's colors — WPF
/// has no built-in "follow this enum" theme abstraction the way SwiftUI's
/// <c>.preferredColorScheme</c> does, so this is the Windows equivalent of
/// <c>SenseCAP_WeatherApp.swift</c>'s <c>.preferredColorScheme(theme.colorScheme)</c>.
/// Every view that paints with a <c>DynamicResource</c> brush key repaints
/// automatically the moment <see cref="Apply"/> reassigns that key; no view
/// needs to know a theme change happened.
///
/// This replaces each dictionary entry with a brand-new brush object rather
/// than mutating one shared brush's <c>Color</c> in place, which an earlier
/// version of this file tried and which crashed: WPF freezes a Freezable
/// (brushes included) the moment it's consumed through a Style Setter — as
/// every <c>{DynamicResource Brush.*}</c> reference in App.xaml's Window/
/// control styles does — making `brush.Color = ...` throw
/// <see cref="InvalidOperationException"/> ("...because it is in a
/// read-only state") on the very next theme change. Reassigning
/// <c>resources[key]</c> to a fresh, never-yet-frozen brush sidesteps that
/// entirely, and is the standard, documented pattern for live WPF theme
/// switching.
/// </summary>
public static class ThemeManager
{
    private static bool _initialized;

    /// <summary>Every brush key this app themes, and its light/dark color pair — the single source of truth both palettes are built from.</summary>
    private static readonly (string Key, Color Light, Color Dark)[] Palette =
    [
        ("Brush.WindowBackground", Color.FromRgb(0xF5, 0xF5, 0xF7), Color.FromRgb(0x1C, 0x1C, 0x1E)),
        ("Brush.CardBackground", Color.FromRgb(0xFF, 0xFF, 0xFF), Color.FromRgb(0x2C, 0x2C, 0x2E)),
        ("Brush.Border", Color.FromRgb(0xD9, 0xD9, 0xDE), Color.FromRgb(0x3D, 0x3D, 0x40)),
        ("Brush.TextPrimary", Color.FromRgb(0x1A, 0x1A, 0x1E), Color.FromRgb(0xF2, 0xF2, 0xF5)),
        ("Brush.TextSecondary", Color.FromRgb(0x6E, 0x6E, 0x76), Color.FromRgb(0xA9, 0xA9, 0xB2)),
        ("Brush.TextTertiary", Color.FromRgb(0x9A, 0x9A, 0xA2), Color.FromRgb(0x80, 0x80, 0x88)),
        ("Brush.Accent", Color.FromRgb(0x2F, 0x7D, 0xE1), Color.FromRgb(0x5B, 0x9B, 0xF2)),
        ("Brush.AccentSoft", Color.FromArgb(0x24, 0x2F, 0x7D, 0xE1), Color.FromArgb(0x30, 0x5B, 0x9B, 0xF2)),
        ("Brush.Error", Color.FromRgb(0xD0, 0x3B, 0x3B), Color.FromRgb(0xEB, 0x6A, 0x6A)),
        // The dashboard's station-warning banner (stale readings, offline, low battery) — orange, darker in light mode for contrast.
        ("Brush.Warning", Color.FromRgb(0xB3, 0x5A, 0x00), Color.FromRgb(0xF0, 0x9A, 0x3E)),
        ("Brush.TabStripBackground", Color.FromRgb(0xE8, 0xE8, 0xED), Color.FromRgb(0x14, 0x14, 0x15)),
        ("Brush.TabSelectedBackground", Color.FromRgb(0xFF, 0xFF, 0xFF), Color.FromRgb(0x2C, 0x2C, 0x2E)),
        // Badge palette — matches the .badge CSS classes in apache/cgi-bin/current_weather.py, same hex values as the iOS/macOS apps' SeverityBadge; identical in both themes (a badge's color communicates a risk tier, not light/dark chrome).
        ("Brush.Severity.Good", Color.FromRgb(0x0C, 0xA3, 0x0C), Color.FromRgb(0x0C, 0xA3, 0x0C)),
        ("Brush.Severity.Warning", Color.FromRgb(0xFA, 0xB2, 0x19), Color.FromRgb(0xFA, 0xB2, 0x19)),
        ("Brush.Severity.Serious", Color.FromRgb(0xEC, 0x83, 0x5A), Color.FromRgb(0xEC, 0x83, 0x5A)),
        ("Brush.Severity.Critical", Color.FromRgb(0xD0, 0x3B, 0x3B), Color.FromRgb(0xD0, 0x3B, 0x3B)),
        ("Brush.Severity.GoodText", Colors.White, Colors.White),
        ("Brush.Severity.WarningText", Color.FromRgb(0x1A, 0x1A, 0x19), Color.FromRgb(0x1A, 0x1A, 0x19)),
        ("Brush.Severity.SeriousText", Color.FromRgb(0x1A, 0x1A, 0x19), Color.FromRgb(0x1A, 0x1A, 0x19)),
        ("Brush.Severity.CriticalText", Colors.White, Colors.White),
    ];

    /// <summary>
    /// Applies the theme implied by <see cref="AppSettings.Instance"/>'s
    /// current <see cref="AppTheme"/> (resolving <see cref="AppTheme.System"/>
    /// against Windows' own light/dark setting), and — the first time this
    /// is called — subscribes to both <see cref="AppSettings.PropertyChanged"/>
    /// and Windows' system-theme-changed notification so every later change
    /// re-applies automatically.
    /// </summary>
    public static void Initialize()
    {
        Apply();
        if (!_initialized)
        {
            _initialized = true;
            AppSettings.Instance.PropertyChanged += (_, e) =>
            {
                if (e.PropertyName == nameof(AppSettings.Theme))
                {
                    Apply();
                }
            };
            SystemEvents.UserPreferenceChanged += (_, e) =>
            {
                if (e.Category != UserPreferenceCategory.General || AppSettings.Instance.Theme != AppTheme.System)
                {
                    return;
                }
                // SystemEvents raises on its own dedicated thread, not the UI
                // thread. Apply() writes Application.Current.Resources, which
                // is not thread-safe and throws "The calling thread cannot
                // access this object because a different thread owns it" when
                // touched from anywhere else — so the hop to the dispatcher is
                // required, not merely tidy.
                Application.Current?.Dispatcher.Invoke(Apply);
            };
        }
    }

    private static void Apply()
    {
        var isDark = AppSettings.Instance.Theme switch
        {
            AppTheme.Light => false,
            AppTheme.Dark => true,
            _ => IsWindowsAppsUsingDarkTheme(),
        };

        var resources = Application.Current.Resources;
        foreach (var (key, light, dark) in Palette)
        {
            resources[key] = new SolidColorBrush(isDark ? dark : light);
        }
    }

    /// <summary>Reads Windows' own "Choose your color" > app-mode setting from the registry — the same value Windows' own Settings app and every theme-aware Win32 app reads.</summary>
    private static bool IsWindowsAppsUsingDarkTheme()
    {
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(
                @"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize");
            var value = key?.GetValue("AppsUseLightTheme");
            return value is int intValue && intValue == 0;
        }
        catch
        {
            return false; // default to light if the setting can't be read
        }
    }
}
