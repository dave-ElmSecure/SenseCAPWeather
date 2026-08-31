using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Models;

namespace SenseCAP_WeatherTests.Models;

/// <summary>
/// Tests for CredentialManagerStore (Models/CredentialManagerStore.cs),
/// exercised against the real Windows Credential Manager under a dedicated
/// test key that's cleaned up after each test: set/get/delete round trips,
/// overwrite behavior, and deleting a key that was never set.
/// </summary>
[TestClass]
public sealed class CredentialManagerStoreTests
{
    /// <summary>The dedicated Credential Manager account name used by every test in this class.</summary>
    private const string Key = "tests.credential-manager-key";

    /// <summary>Deletes the test key so no test leaves state behind for the next run.</summary>
    [TestCleanup]
    public void Cleanup() => CredentialManagerStore.Delete(Key);

    /// <summary>Reading a key with nothing stored under it must return null.</summary>
    [TestMethod]
    public void GetReturnsNullWhenNothingStored()
    {
        CredentialManagerStore.Delete(Key);
        Assert.IsNull(CredentialManagerStore.Get(Key));
    }

    /// <summary>A value written with Set() must read back unchanged via Get().</summary>
    [TestMethod]
    public void SetThenGetRoundTrips()
    {
        CredentialManagerStore.Set("secret-value", Key);
        Assert.AreEqual("secret-value", CredentialManagerStore.Get(Key));
    }

    /// <summary>A second Set() call for the same key must overwrite the first value.</summary>
    [TestMethod]
    public void SetOverwritesExistingValue()
    {
        CredentialManagerStore.Set("first", Key);
        CredentialManagerStore.Set("second", Key);
        Assert.AreEqual("second", CredentialManagerStore.Get(Key));
    }

    /// <summary>Delete() must remove a previously-set value, so a later Get() returns null.</summary>
    [TestMethod]
    public void DeleteRemovesValue()
    {
        CredentialManagerStore.Set("value", Key);
        CredentialManagerStore.Delete(Key);
        Assert.IsNull(CredentialManagerStore.Get(Key));
    }

    /// <summary>Deleting a key that was never set must not throw or crash.</summary>
    [TestMethod]
    public void DeletingNonexistentKeyDoesNotThrowOrCrash()
    {
        CredentialManagerStore.Delete("tests.never-set");
    }
}
