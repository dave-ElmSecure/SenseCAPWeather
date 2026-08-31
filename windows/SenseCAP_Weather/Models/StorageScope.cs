namespace SenseCAP_Weather.Models;

/// <summary>
/// An optional suffix applied to every persistent-storage location this app
/// owns — <see cref="AppSettings"/>'s settings file directory and
/// <see cref="CredentialManagerStore"/>'s Credential Manager target-name
/// prefix — so a process can be pointed at its own isolated copy of both.
///
/// It exists for the test suite. <c>CredentialsStoreTests</c> and
/// <c>CredentialManagerStoreTests</c> deliberately exercise the real
/// Credential Manager and the real settings file rather than a mock (the same
/// "against the real Keychain/UserDefaults" approach the iOS/macOS suites
/// take), and they clear that storage before and after each test — which,
/// unscoped, wipes whatever real SenseCAP credentials happen to be saved on
/// the machine running the tests. Setting <see cref="EnvironmentVariable"/>
/// before the first access to either store moves all of it aside, so a test
/// run is destructive only to its own scope.
///
/// Read once into a static field: both stores capture their paths in static
/// initializers, so changing the variable mid-process would have no effect
/// anyway, and pretending otherwise would be misleading.
/// </summary>
public static class StorageScope
{
    /// <summary>Environment variable naming the scope. Unset (the normal case, and every real user-facing run) means no suffix at all, so the storage locations are exactly what they were before this type existed.</summary>
    public const string EnvironmentVariable = "SENSECAP_WEATHER_STORAGE_SCOPE";

    /// <summary>The suffix to append, including its leading separator — or an empty string when <see cref="EnvironmentVariable"/> is unset or blank.</summary>
    public static readonly string Suffix = Resolve();

    private static string Resolve()
    {
        var value = Environment.GetEnvironmentVariable(EnvironmentVariable);
        return string.IsNullOrWhiteSpace(value) ? string.Empty : "." + value.Trim();
    }
}
