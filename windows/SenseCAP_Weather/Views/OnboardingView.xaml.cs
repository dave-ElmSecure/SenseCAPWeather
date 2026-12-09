using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Networking;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>
/// First-run credential prompt. Runs exactly once — <see cref="CredentialsStore.Save"/>
/// persists to Credential Manager/<see cref="AppSettings"/>, so MainWindow
/// switches straight to <see cref="HomeView"/> on every later launch.
/// Mirrors ios/macOS's OnboardingView.swift.
/// </summary>
public partial class OnboardingView : UserControl
{
    public OnboardingView()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
    }

    private async void SubmitButton_Click(object sender, RoutedEventArgs e)
    {
        var deviceEUI = DeviceEuiBox.Text.Trim();
        var apiID = ApiIdBox.Text.Trim();
        var apiKey = ApiKeyBox.Password.Trim();
        if (deviceEUI.Length == 0 || apiID.Length == 0 || apiKey.Length == 0)
        {
            ShowError(Loc.T("Fill in all three fields."));
            return;
        }

        SubmitButton.IsEnabled = false;
        SubmitButton.Content = Loc.T("Verifying...");
        ErrorText.Visibility = Visibility.Collapsed;

        var credentials = new Credentials(deviceEUI, apiID, apiKey);
        var client = new SenseCAPClient(credentials);
        try
        {
            await client.FetchLatestReadingsAsync();
            App.CredentialsStore.Save(credentials);
        }
        catch (Exception ex)
        {
            ShowError(ex.Message);
        }
        finally
        {
            SubmitButton.IsEnabled = true;
            SubmitButton.Content = Loc.T("Get Started");
        }
    }

    private void ShowError(string message)
    {
        ErrorText.Text = message;
        ErrorText.Visibility = Visibility.Visible;
    }
}
