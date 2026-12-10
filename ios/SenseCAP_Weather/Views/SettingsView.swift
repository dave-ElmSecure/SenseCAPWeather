import SwiftUI

/// The dashboard's Settings screen, opened from its ellipsis toolbar
/// button — a top-level list of two dedicated pages (Appearance, Units)
/// plus the destructive "Change Device / Credentials" action, replacing
/// the old flat overflow Menu that crammed all four pickers plus that
/// action into a single crowded dropdown.
struct SettingsView: View {
    /// Dismisses this sheet, bound to the "Done" toolbar button.
    @Environment(\.dismiss) private var dismiss

    /// Set (after dismissing this sheet) by "Change Device / Credentials"
    /// below. DashboardView owns the actual confirmationDialog — bound in
    /// from there rather than declared here, since it needs to be visible
    /// over the dashboard itself once this sheet has closed, not tied to
    /// this sheet's own (about-to-be-gone) presentation.
    @Binding var showingResetConfirmation: Bool

    /// The dashboard's tiles in their current order, for the Tile Order
    /// page — passed in from DashboardView, which knows which tiles exist.
    let tiles: [TileOrderItem]

    /// Whether the "Add SenseCAP Indicator" sheet (device discovery/pairing
    /// — see AddIndicatorView.swift) is open.
    @State private var showingAddIndicator = false

    var body: some View {
        NavigationStack {
            List {
                Section {
                    NavigationLink {
                        AppearanceSettingsView()
                    } label: {
                        Label("Appearance", systemImage: "circle.lefthalf.filled")
                    }
                    NavigationLink {
                        UnitsSettingsView()
                    } label: {
                        Label("Units", systemImage: "ruler")
                    }
                    NavigationLink {
                        TileOrderSettingsView(tiles: tiles)
                    } label: {
                        Label("Tile Order", systemImage: "square.grid.2x2")
                    }
                }
                Section {
                    Button {
                        showingAddIndicator = true
                    } label: {
                        Label("Add SenseCAP Indicator", systemImage: "antenna.radiowaves.left.and.right")
                    }
                } footer: {
                    Text("Pair a SenseCAP Indicator on this Wi-Fi network to show your station's readings on it.")
                }
                Section {
                    Button(role: .destructive) {
                        // Dismiss first — the confirmationDialog belongs to
                        // DashboardView, underneath this sheet, so it needs
                        // this sheet out of the way before it can show.
                        dismiss()
                        showingResetConfirmation = true
                    } label: {
                        Label("Change Device / Credentials", systemImage: "gearshape")
                    }
                }
                Section {
                    NavigationLink {
                        AboutView()
                    } label: {
                        Label("About", systemImage: "info.circle")
                    }
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .sheet(isPresented: $showingAddIndicator) {
                AddIndicatorView()
            }
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Done") { dismiss() }
                }
            }
        }
    }
}

/// The Settings screen's "Appearance" page — a single Light/Dark/System
/// picker, `.inline`-styled so it renders as tappable checkmark rows (the
/// standard List-embedded picker look) rather than the compact dropdown a
/// bare `Picker` defaults to outside a List.
struct AppearanceSettingsView: View {
    /// The user's chosen display theme, persisted under the "appTheme" key.
    @AppStorage("appTheme") private var theme = AppTheme.system

    var body: some View {
        List {
            // .labelsHidden() — see UnitsSettingsView's matching comment;
            // same duplication here, just against the page's own
            // navigationTitle instead of a Section header.
            Picker("Appearance", selection: $theme) {
                ForEach(AppTheme.allCases) { theme in
                    Label(theme.label, systemImage: theme.systemImage).tag(theme)
                }
            }
            .pickerStyle(.inline)
            .labelsHidden()
        }
        .navigationTitle("Appearance")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The Settings screen's "Units" page — Temperature/Pressure/Wind Speed
/// pickers, one per section (same `.inline` styling as AppearanceSettingsView),
/// for the tiles/history charts and (on iOS/macOS) the forecast cards —
/// see UnitPreferences.swift.
struct UnitsSettingsView: View {
    /// The user's chosen display units — see UnitPreferences.swift.
    @AppStorage(UnitPreferenceKeys.temperature) private var temperatureUnit = UnitPreferenceKeys.defaultTemperature
    @AppStorage(UnitPreferenceKeys.pressure) private var pressureUnit = UnitPreferenceKeys.defaultPressure
    @AppStorage(UnitPreferenceKeys.speed) private var speedUnit = UnitPreferenceKeys.defaultSpeed

    var body: some View {
        List {
            // Each Picker keeps its title (VoiceOver still needs one) but
            // hides it visually via .labelsHidden() — .inline style repeats
            // the title as its own in-section row, which duplicated the
            // Section header above it before this.
            Section("Temperature") {
                Picker("Temperature", selection: $temperatureUnit) {
                    ForEach(TemperatureUnit.allCasesSortedByLabel) { unit in
                        Text(unit.label).tag(unit)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()
            }
            Section("Pressure") {
                Picker("Pressure", selection: $pressureUnit) {
                    ForEach(PressureUnit.allCasesSortedByLabel) { unit in
                        Text(unit.label).tag(unit)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()
            }
            Section("Wind Speed") {
                Picker("Wind Speed", selection: $speedUnit) {
                    ForEach(SpeedUnit.allCasesSortedByLabel) { unit in
                        Text(unit.label).tag(unit)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()
            }
        }
        .navigationTitle("Units")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The Settings screen's "Tile Order" page — the dashboard's tiles as a
/// list to drag into a new order, saved immediately (see TileOrder.swift)
/// so the dashboard behind this sheet rearranges as you go, plus "Reset to
/// Default Order".
struct TileOrderSettingsView: View {
    /// The dashboard's tiles in their current order, as DashboardView
    /// passed them in; seeds `items`.
    let tiles: [TileOrderItem]

    /// The saved custom order (see TileOrder.swift); "" = default order.
    @AppStorage(TileOrder.storageKey) private var tileOrderStorage = ""
    /// The tiles switched off (see TileOrder.swift); "" = all shown.
    @AppStorage(TileOrder.hiddenStorageKey) private var hiddenTilesStorage = ""
    /// The rows as currently arranged on this page.
    @State private var items: [TileOrderItem] = []

    var body: some View {
        List {
            if items.isEmpty {
                Text("The dashboard's tiles will appear here once its readings have loaded.")
                    .foregroundStyle(.secondary)
            } else {
                Section {
                    ForEach(items) { item in
                        Toggle(isOn: shownBinding(for: item.id)) {
                            Label(item.label, systemImage: item.systemImage)
                        }
                    }
                    .onMove(perform: move)
                } footer: {
                    Text("Drag the tiles into the order you want on the dashboard. Switch a tile off to hide it.")
                }
                Section {
                    Button("Reset to Default", action: resetToDefault)
                        .disabled(tileOrderStorage.isEmpty && hiddenTilesStorage.isEmpty)
                } footer: {
                    Text("Restores the default order and shows every tile.")
                }
            }
        }
        // Always in edit mode, so every row shows its drag handle
        // without an extra "Edit" tap.
        .environment(\.editMode, .constant(.active))
        .navigationTitle("Tile Order")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { items = tiles }
    }

    /// Moves rows on this page and saves the new order.
    ///
    /// - Parameters:
    ///   - source: Offsets of the rows being moved.
    ///   - destination: Offset they move to, as `Array.move` expects.
    private func move(from source: IndexSet, to destination: Int) {
        items.move(fromOffsets: source, toOffset: destination)
        let saved = TileOrder.saving(displayed: items.map(\.id), previouslySaved: TileOrder.decode(tileOrderStorage))
        tileOrderStorage = TileOrder.encode(saved)
    }

    /// A binding for one row's switch: on = the tile is shown. Writing it
    /// saves the hidden list at once, so the dashboard updates as you go.
    ///
    /// - Parameter id: The row's tile ID.
    /// - Returns: The binding.
    private func shownBinding(for id: String) -> Binding<Bool> {
        Binding(
            get: { !TileOrder.decode(hiddenTilesStorage).contains(id) },
            set: { shown in
                let updated = TileOrder.settingHidden(id, hidden: !shown, in: TileOrder.decode(hiddenTilesStorage))
                hiddenTilesStorage = TileOrder.encode(updated)
            }
        )
    }

    /// Clears the custom order and the hidden list, putting the rows back in
    /// the default order with every tile shown.
    private func resetToDefault() {
        hiddenTilesStorage = ""
        tileOrderStorage = ""
        let defaultOrder = TileOrder.ordered(items.map(\.id), saved: [])
        items.sort { defaultOrder.firstIndex(of: $0.id)! < defaultOrder.firstIndex(of: $1.id)! }
    }
}

#Preview {
    SettingsView(showingResetConfirmation: .constant(false), tiles: [
        TileOrderItem(id: "4097", label: "Temperature", systemImage: "thermometer"),
        TileOrderItem(id: TileOrder.airQualityTileID, label: "Air Quality", systemImage: "aqi.medium"),
    ])
}
