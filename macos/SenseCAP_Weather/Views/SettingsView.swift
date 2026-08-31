import SwiftUI

/// The dashboard's Settings screen, opened from its ellipsis toolbar
/// button — a top-level list of two dedicated pages (Appearance, Units)
/// plus the destructive "Change Device / Credentials" action, replacing
/// the old flat overflow Menu that crammed all four pickers plus that
/// action into a single crowded dropdown. Mirrors
/// ios/SenseCAP_Weather/Views/SettingsView.swift almost exactly — the only
/// differences are the same ones HistoryChartView.swift's doc comment
/// gives: no `.navigationBarTitleDisplayMode` on macOS, and an explicit
/// `.frame` in place of iOS's `.presentationDetents` (a macOS sheet has no
/// built-in "medium/large" snapping to give it a sensible default size).
struct SettingsView: View {
    /// Dismisses this sheet, bound to the "Done" toolbar button.
    @Environment(\.dismiss) private var dismiss

    /// Set (after dismissing this sheet) by "Change Device / Credentials"
    /// below. DashboardView owns the actual confirmationDialog — bound in
    /// from there rather than declared here, since it needs to be visible
    /// over the dashboard itself once this sheet has closed, not tied to
    /// this sheet's own (about-to-be-gone) presentation.
    @Binding var showingResetConfirmation: Bool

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
            }
            .navigationTitle("Settings")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
        .frame(minWidth: 360, minHeight: 360)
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
    }
}

/// The Settings screen's "Units" page — Temperature/Pressure/Wind Speed
/// pickers, one per section (same `.inline` styling as AppearanceSettingsView),
/// for the tiles/history charts and the forecast cards — see
/// UnitPreferences.swift.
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
    }
}

#Preview {
    SettingsView(showingResetConfirmation: .constant(false))
}
