import SwiftUI

/// First-run credential prompt. Runs exactly once — CredentialsStore.save()
/// persists to Keychain/UserDefaults, so WeatherStationApp switches straight
/// to HomeView on every later launch. Mirrors ios/WeatherStation/Views/OnboardingView.swift
/// — no `.textInputAutocapitalization()` here, since that modifier doesn't
/// exist on macOS (typing with a physical keyboard has no equivalent
/// on-screen-keyboard shift-state to control).
struct OnboardingView: View {
    @Environment(CredentialsStore.self) private var credentialsStore

    @State private var deviceEUI = ""
    @State private var apiID = ""
    @State private var apiKey = ""
    @State private var isVerifying = false
    @State private var errorMessage: String?

    private var canSubmit: Bool {
        !deviceEUI.trimmingCharacters(in: .whitespaces).isEmpty
            && !apiID.trimmingCharacters(in: .whitespaces).isEmpty
            && !apiKey.trimmingCharacters(in: .whitespaces).isEmpty
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Label("Connect your weather station", systemImage: "sensor.fill")
                        .font(.headline)
                    Text("Found in the SenseCAP Portal under your device, and under Security → Access API keys.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                .listRowBackground(Color.clear)

                Section("Device") {
                    TextField("Device EUI", text: $deviceEUI)
                        .autocorrectionDisabled()
                }

                Section("SenseCAP API Credentials") {
                    TextField("Application ID", text: $apiID)
                        .autocorrectionDisabled()
                    SecureField("API Key", text: $apiKey)
                }

                if let errorMessage {
                    Section {
                        Label(errorMessage, systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(.red)
                            .font(.footnote)
                    }
                }

                Section {
                    Button {
                        Task { await verifyAndSave() }
                    } label: {
                        HStack {
                            Spacer()
                            if isVerifying {
                                ProgressView()
                            } else {
                                Text("Get Started")
                                    .fontWeight(.semibold)
                            }
                            Spacer()
                        }
                    }
                    .disabled(!canSubmit || isVerifying)
                }
            }
            .formStyle(.grouped)
            .navigationTitle("Weather Station")
        }
        .frame(minWidth: 420, minHeight: 480)
    }

    private func verifyAndSave() async {
        errorMessage = nil
        isVerifying = true
        defer { isVerifying = false }

        let trimmed = Credentials(
            deviceEUI: deviceEUI.trimmingCharacters(in: .whitespaces),
            apiID: apiID.trimmingCharacters(in: .whitespaces),
            apiKey: apiKey.trimmingCharacters(in: .whitespaces)
        )
        let client = SenseCAPClient(credentials: trimmed)
        do {
            _ = try await client.fetchLatestReadings()
            credentialsStore.save(trimmed)
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }
}

#Preview {
    OnboardingView()
        .environment(CredentialsStore())
}
