using System.Globalization;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests;

/// <summary>
/// Redirects every persistent store this app owns — the Credential Manager
/// target-name prefix and the <c>%LOCALAPPDATA%</c> settings file — to a
/// test-only scope, before any test touches either.
///
/// <c>CredentialsStoreTests</c>/<c>CredentialManagerStoreTests</c> run against
/// the real Credential Manager and the real settings file on purpose (the same
/// "against the real Keychain/UserDefaults" approach the iOS/macOS suites
/// take), and clear that storage around each test. Without this, running the
/// suite would delete whatever real SenseCAP credentials the developer had
/// saved on the machine. With it, the suite only ever destroys its own scope.
///
/// This must run before the first access to <see cref="AppSettings"/> or
/// <see cref="CredentialManagerStore"/>, since both capture their storage
/// location in a static initializer — which is exactly what
/// <c>[AssemblyInitialize]</c> guarantees.
///
/// It also pins the UI language to English: the app translates its labels
/// into the Windows display language (see Support/Loc.cs), and the tests
/// assert the English text, so they would fail on, say, a French Windows
/// install without this. The translated labels are cached in static
/// initializers too (e.g. MeasurementInfo's table), which is why this has
/// to happen before any test runs.
/// </summary>
[TestClass]
public static class AssemblyStorageScope
{
    [AssemblyInitialize]
    public static void Initialize(TestContext context)
    {
        _ = context;
        Environment.SetEnvironmentVariable(StorageScope.EnvironmentVariable, "tests");
        var english = CultureInfo.GetCultureInfo("en-US");
        CultureInfo.DefaultThreadCurrentUICulture = english;
        CultureInfo.CurrentUICulture = english;
    }
}
