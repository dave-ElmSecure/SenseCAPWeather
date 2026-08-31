using System.ComponentModel;

namespace SenseCAP_Weather.Models;

/// <summary>
/// The three values collected once during onboarding (mirrors apache/config.ini's
/// [sensecap] section: device_eui, api_id, api_key).
/// </summary>
/// <param name="DeviceEUI">The SenseCAP device EUI identifying which station this app talks to.</param>
/// <param name="ApiID">SenseCAP application/API ID, used for HTTP Basic auth.</param>
/// <param name="ApiKey">SenseCAP API key, used for HTTP Basic auth.</param>
public sealed record Credentials(string DeviceEUI, string ApiID, string ApiKey);

/// <summary>
/// Persists credentials so onboarding only ever runs once. The device EUI
/// isn't a secret, so it lives in <see cref="AppSettings"/>; the API ID/key
/// go in Windows Credential Manager via <see cref="CredentialManagerStore"/>,
/// matching how a real credential belongs on this platform.
/// </summary>
public sealed class CredentialsStore : INotifyPropertyChanged
{
    /// <summary>Credential Manager account names, namespaced here so they can't be mistyped inline at each call site below.</summary>
    private static class Key
    {
        public const string ApiID = "apiID";
        public const string ApiKey = "apiKey";
    }

    /// <inheritdoc/>
    public event PropertyChangedEventHandler? PropertyChanged;

    private Credentials? _credentials;

    /// <summary>The currently-saved credentials, or null if onboarding hasn't completed yet (or <see cref="Clear"/> was called). Settable only from within this class.</summary>
    public Credentials? Current
    {
        get => _credentials;
        private set
        {
            if (_credentials == value)
            {
                return;
            }
            _credentials = value;
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(nameof(Current)));
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(nameof(HasCredentials)));
        }
    }

    /// <summary>Whether onboarding has already completed and credentials are on file.</summary>
    public bool HasCredentials => Current != null;

    /// <summary>Creates the store, loading any previously-saved credentials from <see cref="AppSettings"/>/Credential Manager immediately.</summary>
    public CredentialsStore()
    {
        _credentials = LoadFromDisk();
    }

    /// <summary>
    /// Persists <paramref name="credentials"/> (device EUI to <see cref="AppSettings"/>, API ID/key to Credential Manager) and updates <see cref="Current"/> to match.
    /// </summary>
    /// <param name="credentials">The values to save.</param>
    public void Save(Credentials credentials)
    {
        AppSettings.Instance.DeviceEUI = credentials.DeviceEUI;
        CredentialManagerStore.Set(credentials.ApiID, Key.ApiID);
        CredentialManagerStore.Set(credentials.ApiKey, Key.ApiKey);
        Current = credentials;
    }

    /// <summary>Clears saved credentials so onboarding runs again (e.g. "Change Device / Credentials" in Settings).</summary>
    public void Clear()
    {
        AppSettings.Instance.ClearDeviceEUI();
        CredentialManagerStore.Delete(Key.ApiID);
        CredentialManagerStore.Delete(Key.ApiKey);
        Current = null;
    }

    /// <summary>
    /// Loads a <see cref="Credentials"/> value from <see cref="AppSettings"/>/Credential Manager, if a complete set is present.
    /// </summary>
    /// <returns>The saved credentials, or null if any of the three pieces is missing or empty (treated as "never onboarded").</returns>
    private static Credentials? LoadFromDisk()
    {
        var deviceEUI = AppSettings.Instance.DeviceEUI;
        var apiID = CredentialManagerStore.Get(Key.ApiID);
        var apiKey = CredentialManagerStore.Get(Key.ApiKey);
        if (string.IsNullOrEmpty(deviceEUI) || string.IsNullOrEmpty(apiID) || string.IsNullOrEmpty(apiKey))
        {
            return null;
        }
        return new Credentials(deviceEUI, apiID, apiKey);
    }
}
