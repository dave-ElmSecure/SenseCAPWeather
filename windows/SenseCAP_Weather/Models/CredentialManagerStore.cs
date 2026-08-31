using System.Runtime.InteropServices;

namespace SenseCAP_Weather.Models;

/// <summary>
/// Minimal wrapper around the Win32 Credential Manager API (advapi32.dll's
/// CredWrite/CredRead/CredDelete) — no third-party dependency, matching the
/// rest of this project's framework-only approach, and the closest Windows
/// equivalent of macOS/iOS's Keychain Services (Models/KeychainStore.swift
/// there). Stores simple UTF-16 string secrets under a fixed target-name
/// prefix. Every entry is written with CRED_PERSIST_LOCAL_MACHINE, which
/// despite its name does not share the credential across Windows users: the
/// Credential Manager always scopes an entry to the credential set of the
/// account that wrote it. The persist flag only chooses how long it survives
/// (SESSION: until logoff; LOCAL_MACHINE: indefinitely on this machine, which
/// is what a "stay signed in" credential wants; ENTERPRISE: the same but
/// roaming with the user's profile). Roaming is the part this app declines
/// — see <see cref="Persist"/>.
/// </summary>
public static class CredentialManagerStore
{
    /// <summary>The target-name prefix every credential this app stores uses, so they're grouped and distinguishable from any other app's Credential Manager entries. Carries <see cref="StorageScope.Suffix"/> so a test run can be isolated from the real user's saved credentials; empty in every normal run, leaving the prefix exactly as it was.</summary>
    private static readonly string TargetPrefix = $"SenseCAP_Weather.credentials{StorageScope.Suffix}:";

    private const int CredTypeGeneric = 1;
    private const int CredPersistLocalMachine = 2;
    private const uint ErrorNotFound = 1168;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct CREDENTIAL
    {
        public uint Flags;
        public int Type;
        public string TargetName;
        public string? Comment;
        public long LastWritten;
        public uint CredentialBlobSize;
        public IntPtr CredentialBlob;
        public int Persist;
        public uint AttributeCount;
        public IntPtr Attributes;
        public string? TargetAlias;
        public string? UserName;
    }

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool CredWrite(ref CREDENTIAL credential, uint flags);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool CredRead(string target, int type, uint flags, out IntPtr credentialPtr);

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool CredDelete(string target, int type, uint flags);

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern void CredFree(IntPtr buffer);

    /// <summary>
    /// Stores (or overwrites) a string secret under <paramref name="key"/>.
    /// </summary>
    /// <param name="value">The string to store.</param>
    /// <param name="key">The account name to store it under (appended to <see cref="TargetPrefix"/>).</param>
    public static void Set(string value, string key)
    {
        var blob = System.Text.Encoding.Unicode.GetBytes(value);
        var blobPtr = Marshal.AllocHGlobal(blob.Length);
        try
        {
            Marshal.Copy(blob, 0, blobPtr, blob.Length);
            var credential = new CREDENTIAL
            {
                Type = CredTypeGeneric,
                TargetName = TargetPrefix + key,
                CredentialBlobSize = (uint)blob.Length,
                CredentialBlob = blobPtr,
                Persist = CredPersistLocalMachine,
                UserName = key,
            };
            CredWrite(ref credential, 0);
        }
        finally
        {
            Marshal.FreeHGlobal(blobPtr);
        }
    }

    /// <summary>
    /// Retrieves a previously-stored string secret.
    /// </summary>
    /// <param name="key">The account name it was stored under.</param>
    /// <returns>The stored string, or null if nothing is stored under <paramref name="key"/>.</returns>
    public static string? Get(string key)
    {
        if (!CredRead(TargetPrefix + key, CredTypeGeneric, 0, out var credentialPtr))
        {
            return null;
        }
        try
        {
            var credential = Marshal.PtrToStructure<CREDENTIAL>(credentialPtr);
            if (credential.CredentialBlob == IntPtr.Zero || credential.CredentialBlobSize == 0)
            {
                return null;
            }
            var bytes = new byte[credential.CredentialBlobSize];
            Marshal.Copy(credential.CredentialBlob, bytes, 0, bytes.Length);
            return System.Text.Encoding.Unicode.GetString(bytes);
        }
        finally
        {
            CredFree(credentialPtr);
        }
    }

    /// <summary>
    /// Removes a stored secret, if any exists under <paramref name="key"/>.
    /// </summary>
    /// <param name="key">The account name to remove.</param>
    public static void Delete(string key)
    {
        // ERROR_NOT_FOUND just means there was nothing to delete — not a
        // failure worth surfacing (mirrors SecItemDelete's own
        // fire-and-forget style in KeychainStore.swift).
        if (!CredDelete(TargetPrefix + key, CredTypeGeneric, 0))
        {
            var error = (uint)Marshal.GetLastWin32Error();
            if (error != ErrorNotFound)
            {
                // Best-effort, same as the rest of this store — a failed
                // delete leaves a stale credential behind rather than
                // crashing the caller.
            }
        }
    }
}
