using System.Windows;
using System.Windows.Controls;
using SenseCAP_Weather.Formatting;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>Settings dialog — see SettingsWindow.xaml's doc comment.</summary>
public partial class SettingsWindow : Window
{
    /// <summary>Set when "Change Device / Credentials" is chosen; DashboardView.xaml.cs acts on this after the dialog closes, so the confirmation appears over the dashboard rather than a window that's already gone.</summary>
    public bool CredentialsResetRequested { get; private set; }

    private bool _initializing = true;

    /// <summary>The Tile Order list's rows, in their current order; the ListBox's ItemsSource.</summary>
    private readonly System.Collections.ObjectModel.ObservableCollection<TileOrderItem> _tileOrderItems;

    /// <summary>Builds the Settings window.</summary>
    /// <param name="tiles">The dashboard's tiles in their current display order, for the Tile Order list (empty before the first readings load).</param>
    public SettingsWindow(IReadOnlyList<TileOrderItem> tiles)
    {
        InitializeComponent();
        Loc.TranslateTree(this);

        _tileOrderItems = new(tiles);
        TileOrderList.ItemsSource = _tileOrderItems;
        TileOrderPanel.Visibility = tiles.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        TileOrderEmptyText.Visibility = tiles.Count > 0 ? Visibility.Collapsed : Visibility.Visible;
        UpdateTileOrderButtons();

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

    /// <summary>Enables Move Up/Down for the selected row's position, labels Hide/Show for the selected row's state, and enables Reset only when a custom order or hidden tile is saved.</summary>
    private void UpdateTileOrderButtons()
    {
        var index = TileOrderList.SelectedIndex;
        MoveUpButton.IsEnabled = index > 0;
        MoveDownButton.IsEnabled = index >= 0 && index < _tileOrderItems.Count - 1;
        HideTileButton.IsEnabled = index >= 0;
        HideTileButton.Content = index >= 0 && _tileOrderItems[index].Hidden ? Loc.T("Show") : Loc.T("Hide");
        ResetOrderButton.IsEnabled = AppSettings.Instance.TileOrderStorage.Length > 0
            || AppSettings.Instance.HiddenTilesStorage.Length > 0;
    }

    /// <summary>Hides the selected tile, or shows it again if it's hidden, saving at once (see <see cref="TileOrder.SettingHidden"/>) and keeping the row selected.</summary>
    private void HideTileButton_Click(object sender, RoutedEventArgs e)
    {
        var index = TileOrderList.SelectedIndex;
        if (index < 0)
        {
            return;
        }
        var item = _tileOrderItems[index] with { Hidden = !_tileOrderItems[index].Hidden };
        _tileOrderItems[index] = item;
        TileOrderList.SelectedIndex = index;
        var hidden = TileOrder.SettingHidden(item.ID, item.Hidden, TileOrder.Decode(AppSettings.Instance.HiddenTilesStorage));
        AppSettings.Instance.HiddenTilesStorage = TileOrder.Encode(hidden);
        UpdateTileOrderButtons();
    }

    private void TileOrderList_SelectionChanged(object sender, SelectionChangedEventArgs e) => UpdateTileOrderButtons();

    private void MoveUpButton_Click(object sender, RoutedEventArgs e) => MoveSelectedTile(-1);

    private void MoveDownButton_Click(object sender, RoutedEventArgs e) => MoveSelectedTile(+1);

    /// <summary>Moves the selected row one place and saves the new order (see <see cref="TileOrder.Saving"/>), keeping the row selected.</summary>
    /// <param name="offset">-1 to move up, +1 to move down.</param>
    private void MoveSelectedTile(int offset)
    {
        var index = TileOrderList.SelectedIndex;
        var target = index + offset;
        if (index < 0 || target < 0 || target >= _tileOrderItems.Count)
        {
            return;
        }
        _tileOrderItems.Move(index, target);
        TileOrderList.SelectedIndex = target;
        var saved = TileOrder.Saving(_tileOrderItems.Select(item => item.ID).ToList(), TileOrder.Decode(AppSettings.Instance.TileOrderStorage));
        AppSettings.Instance.TileOrderStorage = TileOrder.Encode(saved);
        UpdateTileOrderButtons();
    }

    /// <summary>Clears the custom order and the hidden list, putting the rows back in the default order with every tile shown.</summary>
    private void ResetOrderButton_Click(object sender, RoutedEventArgs e)
    {
        AppSettings.Instance.TileOrderStorage = "";
        AppSettings.Instance.HiddenTilesStorage = "";
        var defaultOrder = TileOrder.Ordered(_tileOrderItems.Select(item => item.ID), new List<string>());
        var sorted = _tileOrderItems.OrderBy(item => defaultOrder.IndexOf(item.ID)).Select(item => item with { Hidden = false }).ToList();
        _tileOrderItems.Clear();
        foreach (var item in sorted)
        {
            _tileOrderItems.Add(item);
        }
        UpdateTileOrderButtons();
    }

    private void ChangeCredentials_Click(object sender, RoutedEventArgs e)
    {
        CredentialsResetRequested = true;
        Close();
    }

    private void DoneButton_Click(object sender, RoutedEventArgs e) => Close();
}
