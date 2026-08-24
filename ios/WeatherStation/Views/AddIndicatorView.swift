import SwiftUI

/// Discovery/pairing sheet for a SenseCAP Indicator — presented from
/// SettingsView's "Add SenseCAP Indicator" row. Browses the local network
/// for advertised Indicators (IndicatorProvisioningClient.swift) and, on
/// tap, pushes this app's already-saved credentials to one, the same role
/// WatchConnectivityManager plays for the paired Apple Watch (see
/// indicator/README.md's "Credential provisioning").
struct AddIndicatorView: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(CredentialsStore.self) private var credentialsStore

    @State private var client = IndicatorProvisioningClient()
    /// The indicator currently being provisioned, or nil — drives the
    /// per-row spinner and disables the list while a request is in flight.
    @State private var provisioningIndicator: DiscoveredIndicator?
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            List {
                if client.discovered.isEmpty {
                    ContentUnavailableView(
                        "Looking for Indicators…",
                        systemImage: "antenna.radiowaves.left.and.right",
                        description: Text("Make sure your SenseCAP Indicator is powered on and joined to this Wi-Fi network.")
                    )
                } else {
                    ForEach(client.discovered) { indicator in
                        Button {
                            send(to: indicator)
                        } label: {
                            HStack {
                                Label(indicator.name, systemImage: "sun.max.fill")
                                Spacer()
                                if provisioningIndicator == indicator {
                                    ProgressView()
                                }
                            }
                        }
                        .disabled(provisioningIndicator != nil)
                    }
                }
            }
            .navigationTitle("Add SenseCAP Indicator")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
            }
            .alert(
                "Couldn't Reach Indicator",
                isPresented: Binding(get: { errorMessage != nil }, set: { if !$0 { errorMessage = nil } }),
                presenting: errorMessage
            ) { _ in
                Button("OK") { errorMessage = nil }
            } message: { message in
                Text(message)
            }
            .task {
                client.startBrowsing()
            }
            .onDisappear {
                client.stopBrowsing()
            }
        }
    }

    /// Sends `credentialsStore`'s saved credentials to `indicator`,
    /// dismissing this sheet on success or surfacing the failure via
    /// `errorMessage` on failure.
    ///
    /// - Parameter indicator: The discovered device, tapped by the user.
    private func send(to indicator: DiscoveredIndicator) {
        guard let credentials = credentialsStore.credentials else { return }
        provisioningIndicator = indicator
        Task {
            do {
                try await client.provision(credentials, to: indicator)
                dismiss()
            } catch {
                errorMessage = error.localizedDescription
            }
            provisioningIndicator = nil
        }
    }
}

#Preview {
    AddIndicatorView()
        .environment(CredentialsStore())
}
