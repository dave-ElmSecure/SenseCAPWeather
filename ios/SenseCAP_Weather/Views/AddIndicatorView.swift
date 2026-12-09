import SwiftUI

/// Discovery/pairing sheet for a SenseCAP Indicator — presented from
/// SettingsView's "Add SenseCAP Indicator" row. Scans for Indicators
/// advertising over BLE in provisioning mode
/// (IndicatorProvisioningClient.swift) and, once one is picked, collects
/// the Wi-Fi network to join before sending it that plus this app's
/// already-saved SenseCAP credentials — the same role
/// WatchConnectivityManager plays for the paired Apple Watch (see
/// indicator/README.md's "Credential provisioning").
///
/// Two steps, pushed via NavigationStack rather than done as one screen:
/// discovery (this view's own body) then `WiFiCredentialsStep` once a
/// device is tapped. Splitting them keeps the discovery list simple (no
/// per-row form state) and mirrors how a phone joining its own Wi-Fi
/// network on iOS or macOS works — pick a network, then enter its
/// password.
struct AddIndicatorView: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(CredentialsStore.self) private var credentialsStore

    @State private var client = IndicatorProvisioningClient()

    var body: some View {
        NavigationStack {
            List {
                if client.discovered.isEmpty {
                    ContentUnavailableView(
                        client.isScanning ? String(localized: "Looking for Indicators…") : String(localized: "No Indicators Found"),
                        systemImage: "antenna.radiowaves.left.and.right",
                        description: Text("Make sure your SenseCAP Indicator is powered on and showing \"Set Up SenseCAP Indicator\" on its screen.")
                    )
                } else {
                    ForEach(client.discovered) { indicator in
                        NavigationLink(value: indicator) {
                            Label(indicator.name, systemImage: "sun.max.fill")
                        }
                    }
                }
            }
            .navigationTitle("Add SenseCAP Indicator")
            .navigationBarTitleDisplayMode(.inline)
            .navigationDestination(for: DiscoveredIndicator.self) { indicator in
                WiFiCredentialsStep(client: client, indicator: indicator) {
                    dismiss()
                }
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .primaryAction) {
                    if client.isScanning {
                        ProgressView()
                    } else {
                        Button("Rescan") { client.startScanning() }
                    }
                }
            }
            .task {
                client.startScanning()
            }
            .onDisappear {
                client.stopScanning()
            }
        }
    }
}

/// Step two of pairing: collect the Wi-Fi network `indicator` should
/// join, then run the full handshake
/// (`IndicatorProvisioningClient.provision(_:ssid:passPhrase:to:)`) when
/// the user taps "Pair".
private struct WiFiCredentialsStep: View {
    let client: IndicatorProvisioningClient
    let indicator: DiscoveredIndicator
    /// Called once pairing succeeds — `AddIndicatorView` passes `dismiss`
    /// so the whole sheet closes rather than just popping this step.
    let onComplete: () -> Void

    @Environment(CredentialsStore.self) private var credentialsStore

    @State private var ssid = ""
    @State private var password = ""
    @State private var isPairing = false
    @State private var errorMessage: String?

    var body: some View {
        Form {
            Section {
                TextField("Wi-Fi Network Name", text: $ssid)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                SecureField("Wi-Fi Password", text: $password)
            } footer: {
                Text("\(indicator.name) will join this network to reach SenseCAP.")
            }
            Section {
                Button {
                    pair()
                } label: {
                    HStack {
                        Text("Pair")
                        Spacer()
                        if isPairing {
                            ProgressView()
                        }
                    }
                }
                .disabled(ssid.isEmpty || isPairing)
            }
        }
        .navigationTitle(indicator.name)
        .navigationBarTitleDisplayMode(.inline)
        .disabled(isPairing)
        .alert(
            "Couldn't Pair",
            isPresented: Binding(get: { errorMessage != nil }, set: { if !$0 { errorMessage = nil } }),
            presenting: errorMessage
        ) { _ in
            Button("OK") { errorMessage = nil }
        } message: { message in
            Text(message)
        }
    }

    /// Runs the full pairing handshake against `indicator` with the
    /// entered Wi-Fi credentials and this app's saved SenseCAP
    /// credentials, calling `onComplete()` on success or surfacing the
    /// failure via `errorMessage` on failure.
    private func pair() {
        guard let credentials = credentialsStore.credentials else { return }
        isPairing = true
        Task {
            do {
                try await client.provision(credentials, ssid: ssid, passPhrase: password, to: indicator)
                onComplete()
            } catch {
                errorMessage = error.localizedDescription
            }
            isPairing = false
        }
    }
}

// DiscoveredIndicator only needs Hashable (not full Equatable-by-value)
// to work as a NavigationStack path value — `name` uniquely identifies a
// device for the lifetime of one discovery screen, same as its
// `Identifiable` conformance already assumes.
extension DiscoveredIndicator: Hashable {
    static func == (lhs: DiscoveredIndicator, rhs: DiscoveredIndicator) -> Bool {
        lhs.name == rhs.name
    }

    func hash(into hasher: inout Hasher) {
        hasher.combine(name)
    }
}

#Preview {
    AddIndicatorView()
        .environment(CredentialsStore())
}
