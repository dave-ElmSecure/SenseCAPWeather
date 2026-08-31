using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>
/// Tests for CredentialsStore (Models/Credentials.cs), exercised against
/// the real Windows Credential Manager/AppSettings (cleared before and
/// after each test): the fresh-store default state, save-then-reload
/// persistence across instances, and Clear()'s removal behavior.
/// </summary>
[TestClass]
public sealed class CredentialsStoreTests
{
    /// <summary>Clears any credentials left over from a previous test run before each test starts.</summary>
    [TestInitialize]
    public void Setup() => new CredentialsStore().Clear(); // ensure a clean slate regardless of prior test runs

    /// <summary>Clears credentials after each test so no test leaves state behind for the next.</summary>
    [TestCleanup]
    public void Cleanup() => new CredentialsStore().Clear();

    /// <summary>A freshly-constructed store with nothing saved must report HasCredentials == false and Current == null.</summary>
    [TestMethod]
    public void FreshStoreHasNoCredentials()
    {
        var store = new CredentialsStore();
        Assert.IsFalse(store.HasCredentials);
        Assert.IsNull(store.Current);
    }

    /// <summary>Credentials saved by one store instance must be visible (identical) from a freshly-constructed second instance.</summary>
    [TestMethod]
    public void SaveThenReloadPersistsCredentials()
    {
        var store = new CredentialsStore();
        var credentials = new Credentials("EUI123", "id", "key");
        store.Save(credentials);

        var reloaded = new CredentialsStore();
        Assert.AreEqual(credentials, reloaded.Current);
        Assert.IsTrue(reloaded.HasCredentials);
    }

    /// <summary>Clear() must remove credentials both from the in-memory instance and from persisted storage seen by a new instance.</summary>
    [TestMethod]
    public void ClearRemovesCredentials()
    {
        var store = new CredentialsStore();
        store.Save(new Credentials("EUI123", "id", "key"));
        store.Clear();

        Assert.IsNull(store.Current);
        var reloaded = new CredentialsStore();
        Assert.IsFalse(reloaded.HasCredentials);
    }
}
