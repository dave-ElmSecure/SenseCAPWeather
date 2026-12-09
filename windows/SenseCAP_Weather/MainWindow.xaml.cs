using System.Windows;
using SenseCAP_Weather.Views;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather;

/// <summary>
/// The app's single top-level window. Mirrors SenseCAP_WeatherApp.swift's
/// root <c>Group</c>: swaps its content between <see cref="OnboardingView"/>
/// and <see cref="HomeView"/> based on <see cref="App.CredentialsStore"/>,
/// live, whenever credentials are saved or cleared (onboarding completing,
/// or "Change Device / Credentials" in Settings).
/// </summary>
public partial class MainWindow : Window
{
    public MainWindow()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
        App.CredentialsStore.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(Models.CredentialsStore.HasCredentials))
            {
                UpdateContent();
            }
        };
        UpdateContent();
    }

    private void UpdateContent()
    {
        RootContent.Content = App.CredentialsStore.HasCredentials ? new HomeView() : new OnboardingView();
    }
}
