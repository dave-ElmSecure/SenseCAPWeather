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
/// </summary>
[TestClass]
public static class AssemblyStorageScope
{
    [AssemblyInitialize]
    public static void Initialize(TestContext context)
    {
        _ = context;
        Environment.SetEnvironmentVariable(StorageScope.EnvironmentVariable, "tests");
    }
}
