using System.Windows;
using WeatherStation.Models;
using WeatherStation.Support;
using WeatherStation.Views;

namespace WeatherStation;

/// <summary>
/// App entry point — the Windows equivalent of WeatherStationApp.swift.
/// Applies the saved display theme, owns the single <see cref="CredentialsStore"/>
/// instance every view shares, and shows <see cref="MainWindow"/>, which
/// itself picks between onboarding and the main dashboard based on whether
/// credentials are already on file.
/// </summary>
public partial class App : Application
{
    /// <summary>The shared credentials store every view reads/writes through — this app's single source of truth for "are we onboarded yet."</summary>
    public static CredentialsStore CredentialsStore { get; } = new();

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        ThemeManager.Initialize();

        var window = new MainWindow();
        MainWindow = window;
        window.Show();
    }
}
