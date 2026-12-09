import SwiftUI

/// First-run credential prompt. Runs exactly once — CredentialsStore.save()
/// persists to Keychain/UserDefaults, so SenseCAP_WeatherApp switches straight
/// to HomeView on every later launch. Mirrors ios/SenseCAP_Weather/Views/OnboardingView.swift
/// — no `.textInputAutocapitalization()` here, since that modifier doesn't
/// exist on macOS (typing with a physical keyboard has no equivalent
/// on-screen-keyboard shift-state to control).
struct OnboardingView: View {
    /// Shared credentials store; `save(_:)` here triggers the app to swap
    /// this view out for `HomeView`.
    @Environment(CredentialsStore.self) private var credentialsStore

    /// User-entered device EUI, trimmed before use.
    @State private var deviceEUI = ""
    /// User-entered SenseCAP application/API ID, trimmed before use.
    @State private var apiID = ""
    /// User-entered SenseCAP API key, trimmed before use.
    @State private var apiKey = ""
    /// Whether a verify-and-save attempt is currently in flight (disables
    /// the submit button and shows a spinner in its place).
    @State private var isVerifying = false
    /// Message to show if the last verify attempt failed, or nil.
    @State private var errorMessage: String?
    /// Whether the first-run SetupGuideView has been shown and dismissed;
    /// until it has, this view shows the guide instead of the form.
    @AppStorage(SetupGuideView.seenKey) private var hasSeenSetupGuide = false
    /// Whether the guide is open as a sheet from the form's "How do I find these?" link.
    @State private var showingGuide = false

    /// Whether all three fields have non-blank content, enabling the submit button.
    private var canSubmit: Bool {
        !deviceEUI.trimmingCharacters(in: .whitespaces).isEmpty
            && !apiID.trimmingCharacters(in: .whitespaces).isEmpty
            && !apiKey.trimmingCharacters(in: .whitespaces).isEmpty
    }

    var body: some View {
        if hasSeenSetupGuide {
            form
        } else {
            SetupGuideView(buttonTitle: "Continue") { hasSeenSetupGuide = true }
        }
    }

    /// The credentials form: Device EUI, Application ID and API Key, verified
    /// with a live SenseCAP request before they're saved.
    private var form: some View {
        NavigationStack {
            Form {
                Section {
                    Label("Connect your SenseCAP weather station", systemImage: "sensor.fill")
                        .font(.headline)
                    Text("Found in the SenseCAP Portal under your device, and under Security → Access API keys.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Button("How do I find these?") { showingGuide = true }
                        .font(.footnote)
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
            .navigationTitle("SenseCAP Weather")
            .sheet(isPresented: $showingGuide) {
                SetupGuideView(buttonTitle: "Done") { showingGuide = false }
            }
        }
        .frame(minWidth: 420, minHeight: 480)
    }

    /// Validates the entered credentials by attempting a live SenseCAP
    /// fetch, and saves them (advancing past onboarding) only if it
    /// succeeds; otherwise populates `errorMessage`.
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
