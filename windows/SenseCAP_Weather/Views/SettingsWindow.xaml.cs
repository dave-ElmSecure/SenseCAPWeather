using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;

namespace SenseCAP_Weather.Views;

/// <summary>Settings dialog — see SettingsWindow.xaml's doc comment.</summary>
public partial class SettingsWindow : Window
{
    /// <summary>Set when "Change Device / Credentials" is chosen; DashboardView.xaml.cs acts on this after the dialog closes, so the confirmation appears over the dashboard rather than a window that's already gone.</summary>
    public bool CredentialsResetRequested { get; private set; }

    private bool _initializing = true;

    public SettingsWindow()
    {
        InitializeComponent();

        (AppSettings.Instance.Theme switch
        {
            AppTheme.System => ThemeSystem,
            AppTheme.Light => ThemeLight,
            _ => ThemeDark,
        }).IsChecked = true;

        TemperatureCombo.ItemsSource = UnitExtensions.TemperatureUnitsSortedByLabel.Select(u => u.Label()).ToList();
        TemperatureCombo.SelectedIndex = UnitExtensions.TemperatureUnitsSortedByLabel.ToList().IndexOf(AppSettings.Instance.TemperatureUnit);
        PressureCombo.ItemsSource = UnitExtensions.PressureUnitsSortedByLabel.Select(u => u.Label()).ToList();
        PressureCombo.SelectedIndex = UnitExtensions.PressureUnitsSortedByLabel.ToList().IndexOf(AppSettings.Instance.PressureUnit);
        SpeedCombo.ItemsSource = UnitExtensions.SpeedUnitsSortedByLabel.Select(u => u.Label()).ToList();
        SpeedCombo.SelectedIndex = UnitExtensions.SpeedUnitsSortedByLabel.ToList().IndexOf(AppSettings.Instance.SpeedUnit);

        _initializing = false;
    }

    private void ThemeRadio_Checked(object sender, RoutedEventArgs e)
    {
        if (_initializing)
        {
            return;
        }
        AppSettings.Instance.Theme = sender switch
        {
            _ when ReferenceEquals(sender, ThemeLight) => AppTheme.Light,
            _ when ReferenceEquals(sender, ThemeDark) => AppTheme.Dark,
            _ => AppTheme.System,
        };
    }

    private void TemperatureCombo_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_initializing || TemperatureCombo.SelectedIndex < 0)
        {
            return;
        }
        AppSettings.Instance.TemperatureUnit = UnitExtensions.TemperatureUnitsSortedByLabel[TemperatureCombo.SelectedIndex];
    }

    private void PressureCombo_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_initializing || PressureCombo.SelectedIndex < 0)
        {
            return;
        }
        AppSettings.Instance.PressureUnit = UnitExtensions.PressureUnitsSortedByLabel[PressureCombo.SelectedIndex];
    }

    private void SpeedCombo_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_initializing || SpeedCombo.SelectedIndex < 0)
        {
            return;
        }
        AppSettings.Instance.SpeedUnit = UnitExtensions.SpeedUnitsSortedByLabel[SpeedCombo.SelectedIndex];
    }

    private void ChangeCredentials_Click(object sender, RoutedEventArgs e)
    {
        CredentialsResetRequested = true;
        Close();
    }

    private void DoneButton_Click(object sender, RoutedEventArgs e) => Close();
}
