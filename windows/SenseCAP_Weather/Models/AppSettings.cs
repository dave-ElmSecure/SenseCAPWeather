using System.ComponentModel;
using System.IO;
using System.Runtime.CompilerServices;
using System.Text.Json;
using System.Text.Json.Serialization;
using SenseCAP_Weather.Formatting;

namespace SenseCAP_Weather.Models;

/// <summary>
/// Persists the app's non-secret preferences (device EUI, display theme,
/// unit choices) to a small JSON file under <c>%LOCALAPPDATA%</c> — this
/// port's equivalent of the iOS/macOS apps' <c>UserDefaults</c>/
/// <c>@AppStorage</c>. One process-wide singleton (<see cref="Instance"/>)
/// raises <see cref="INotifyPropertyChanged"/> on every change and saves to
/// disk immediately, so every view bound to a property here — the same
/// "every <c>@AppStorage</c> reader for one key stays in sync" behavior
/// SwiftUI gives for free — updates live and survives a relaunch. The
/// device EUI isn't a secret, so it lives here rather than in
/// <see cref="CredentialManagerStore"/>, matching Credentials.cs's own
/// UserDefaults/Keychain split.
/// </summary>
public sealed class AppSettings : INotifyPropertyChanged
{
    // Declared before Instance below: C# runs static field/property
    // initializers in textual declaration order, and Instance's own
    // initializer (Load()) reads FilePath — if FilePath were declared
    // after Instance, Load() would run against FilePath's default value
    // (null) rather than the computed path, silently finding "no settings
    // file" every launch.
    private static readonly string FilePath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        $"SenseCAP_Weather{StorageScope.Suffix}", "settings.json");

    /// <summary>
    /// Enums are written as their names, not their underlying integers.
    /// System.Text.Json's default is the integer, which would silently
    /// reinterpret every saved preference the moment a case is inserted
    /// anywhere but the end of <see cref="AppTheme"/>/<see cref="TemperatureUnit"/>/
    /// <see cref="PressureUnit"/>/<see cref="SpeedUnit"/> — a user's "Knots"
    /// quietly becoming "Mph" on upgrade. Names survive reordering.
    /// </summary>
    private static readonly JsonSerializerOptions SerializerOptions = new()
    {
        Converters = { new JsonStringEnumConverter() },
    };

    /// <summary>The process-wide settings instance every view binds to.</summary>
    public static AppSettings Instance { get; } = Load();

    /// <inheritdoc/>
    public event PropertyChangedEventHandler? PropertyChanged;

    private string? _deviceEUI;
    private AppTheme _theme = AppTheme.System;
    private TemperatureUnit _temperatureUnit = UnitPreferenceDefaults.Temperature;
    private PressureUnit _pressureUnit = UnitPreferenceDefaults.Pressure;
    private SpeedUnit _speedUnit = UnitPreferenceDefaults.Speed;
    private string _tileOrderStorage = "";
    private string _hiddenTilesStorage = "";
    private HistoryRange _windRoseRange = HistoryRange.Day;

    /// <summary>The SenseCAP device EUI, or null if onboarding hasn't completed yet.</summary>
    public string? DeviceEUI
    {
        get => _deviceEUI;
        set => SetProperty(ref _deviceEUI, value);
    }

    /// <summary>The user's chosen display theme.</summary>
    public AppTheme Theme
    {
        get => _theme;
        set => SetProperty(ref _theme, value);
    }

    /// <summary>The user's chosen temperature display unit.</summary>
    public TemperatureUnit TemperatureUnit
    {
        get => _temperatureUnit;
        set => SetProperty(ref _temperatureUnit, value);
    }

    /// <summary>The user's chosen pressure display unit.</summary>
    public PressureUnit PressureUnit
    {
        get => _pressureUnit;
        set => SetProperty(ref _pressureUnit, value);
    }

    /// <summary>The user's chosen wind-speed display unit.</summary>
    public SpeedUnit SpeedUnit
    {
        get => _speedUnit;
        set => SetProperty(ref _speedUnit, value);
    }

    /// <summary>The user's custom dashboard tile order in <see cref="TileOrder"/>'s stored form (tile IDs joined by commas); "" until they change it, or after "Reset to Default Order". Set from Settings → Tile Order.</summary>
    public string TileOrderStorage
    {
        get => _tileOrderStorage;
        set => SetProperty(ref _tileOrderStorage, value ?? "");
    }

    /// <summary>The tiles switched off in Settings → Tile Order, in <see cref="TileOrder"/>'s stored form (IDs joined by commas); "" = every tile shown.</summary>
    public string HiddenTilesStorage
    {
        get => _hiddenTilesStorage;
        set => SetProperty(ref _hiddenTilesStorage, value ?? "");
    }

    /// <summary>The Wind Rose card's picked range (24 hours, 7 days or 30 days), remembered across launches.</summary>
    public HistoryRange WindRoseRange
    {
        get => _windRoseRange;
        set => SetProperty(ref _windRoseRange, value);
    }

    /// <summary>The three unit choices bundled together, for <see cref="ReadingFormatter"/> call sites.</summary>
    public UnitPreferences UnitPreferences => new(TemperatureUnit, PressureUnit, SpeedUnit);

    private AppSettings()
    {
    }

    /// <summary>Loads settings from disk, or returns defaults if the file doesn't exist yet / can't be parsed.</summary>
    private static AppSettings Load()
    {
        var settings = new AppSettings();
        try
        {
            if (File.Exists(FilePath))
            {
                var json = File.ReadAllText(FilePath);
                var stored = JsonSerializer.Deserialize<StoredSettings>(json, SerializerOptions);
                if (stored != null)
                {
                    settings._deviceEUI = stored.DeviceEUI;
                    settings._theme = stored.Theme;
                    settings._temperatureUnit = stored.TemperatureUnit;
                    settings._pressureUnit = stored.PressureUnit;
                    settings._speedUnit = stored.SpeedUnit;
                    // Null in a settings file written before tile ordering existed.
                    settings._tileOrderStorage = stored.TileOrder ?? "";
                    settings._hiddenTilesStorage = stored.HiddenTiles ?? "";
                    settings._windRoseRange = stored.WindRoseRange ?? HistoryRange.Day;
                }
            }
        }
        catch
        {
            // A corrupt/unreadable settings file just falls back to
            // defaults, same spirit as UserDefaults never throwing.
        }
        return settings;
    }

    /// <summary>Clears the device EUI (called alongside clearing the Credential Manager entries — see Credentials.cs's <c>CredentialsStore.Clear()</c>).</summary>
    public void ClearDeviceEUI() => DeviceEUI = null;

    private void SetProperty<T>(ref T field, T value, [CallerMemberName] string? propertyName = null)
    {
        if (EqualityComparer<T>.Default.Equals(field, value))
        {
            return;
        }
        field = value;
        PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(propertyName));
        Save();
    }

    private void Save()
    {
        try
        {
            var directory = Path.GetDirectoryName(FilePath);
            if (directory != null)
            {
                Directory.CreateDirectory(directory);
            }
            var stored = new StoredSettings(DeviceEUI, Theme, TemperatureUnit, PressureUnit, SpeedUnit, TileOrderStorage, HiddenTilesStorage, WindRoseRange);
            // Written to a sibling temp file and moved into place, so an
            // interrupted write (a crash, a power loss) leaves the previous
            // settings intact rather than a truncated file that Load() would
            // silently fall back to defaults on. Same atomic-write shape the
            // poller/publishers and apache/cgi-bin/_cache.py already use.
            var tempPath = FilePath + ".tmp";
            File.WriteAllText(tempPath, JsonSerializer.Serialize(stored, SerializerOptions));
            File.Move(tempPath, FilePath, overwrite: true);
        }
        catch
        {
            // Best-effort persistence — a failed write (e.g. a locked file)
            // just means the in-memory value won't survive a relaunch;
            // it's not worth crashing the app over.
        }
    }

    /// <summary>The on-disk JSON shape. <c>TileOrder</c>/<c>HiddenTiles</c> are the custom tile order's and the hidden tiles' stored forms, and <c>WindRoseRange</c> the Wind Rose card's range, each null when absent (a file from before that feature existed).</summary>
    private sealed record StoredSettings(
        string? DeviceEUI, AppTheme Theme, TemperatureUnit TemperatureUnit, PressureUnit PressureUnit, SpeedUnit SpeedUnit,
        string? TileOrder = null, string? HiddenTiles = null, HistoryRange? WindRoseRange = null);
}
