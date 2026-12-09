import SwiftUI

/// The first-run welcome page: explains what the app needs (a Device EUI, and
/// an Application ID and API Key from the SenseCAP Portal) and where to find
/// each, before OnboardingView asks for them. OnboardingView shows it once, on
/// the first launch (tracked by `SetupGuideView.seenKey`), and again as a sheet
/// from its "How do I find these?" link. Mirrors
/// ios/SenseCAP_Weather/Views/SetupGuideView.swift, plus a minimum size so the
/// window (and the sheet) can't shrink below a readable width.
///
/// The SenseCAP Portal is only in English and Chinese, so the translations
/// quote its menu and field names ("Security → Access API keys", "Create
/// Access Key", "API ID", "Access API key") in English, matching what the
/// user sees there.
struct SetupGuideView: View {
    /// UserDefaults key recording that the guide has been shown and dismissed
    /// once; while false, OnboardingView shows the guide instead of its form.
    static let seenKey = "hasSeenSetupGuide"

    /// The SenseCAP Portal's sign-in page, linked from the guide.
    static let portalURL = URL(string: "https://sensecap.seeed.cc/portal/")!

    /// The button title: "Continue" on first launch, "Done" when reopened as a sheet.
    let buttonTitle: LocalizedStringKey
    /// Called when the user taps the button (advances to, or returns to, the form).
    let onFinish: () -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    VStack(alignment: .leading, spacing: 8) {
                        Image(systemName: "cloud.sun.fill")
                            .font(.system(size: 44))
                            // Hierarchical, in the accent color: the multicolor
                            // style's white cloud vanishes on a light background.
                            .symbolRenderingMode(.hierarchical)
                            .foregroundStyle(.tint)
                        Text("Welcome to SenseCAP Weather")
                            .font(.title.bold())
                        Text("See your SenseCAP weather station's live readings, with forecasts, weather alerts, air quality and radar.")
                            .foregroundStyle(.secondary)
                    }

                    Text("To connect, you need three things from your SenseCAP account. Finding them takes a couple of minutes.")

                    GuideStep(
                        number: 1,
                        title: "Before you start",
                        detail: "Your station needs to be added to your SenseCAP account, using the SenseCAP Mate app. If its readings already show in the SenseCAP Portal, you're ready."
                    )
                    GuideStep(
                        number: 2,
                        title: "Device EUI",
                        detail: "Your station's 16-character ID, such as 2CF7F1C0XXXXXXXX. It's printed on the label on your station, and listed with your device in the SenseCAP Portal and the SenseCAP Mate app."
                    )
                    GuideStep(
                        number: 3,
                        title: "Application ID and API Key",
                        detail: "Sign in to the SenseCAP Portal and open \"Security → Access API keys\". Choose \"Create Access Key\", then copy its \"API ID\" (the Application ID here) and its \"Access API key\" (the API Key)."
                    )

                    Link(destination: Self.portalURL) {
                        Label("Open the SenseCAP Portal", systemImage: "safari")
                    }

                    Label {
                        Text("Your credentials are kept on your own devices, and only sent to SenseCAP to fetch your station's readings.")
                    } icon: {
                        Image(systemName: "lock.fill")
                    }
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                }
                .padding()
                .frame(maxWidth: 600, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .safeAreaInset(edge: .bottom) {
                Button(action: onFinish) {
                    Text(buttonTitle)
                        .fontWeight(.semibold)
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .padding()
                .frame(maxWidth: 600)
                .background(.bar)
            }
        }
        .frame(minWidth: 420, idealWidth: 480, minHeight: 480, idealHeight: 620)
    }
}

/// One numbered step of the guide: a circled number, a heading and a paragraph.
private struct GuideStep: View {
    /// The step's position, 1-based, shown in the circle.
    let number: Int
    /// The step's heading (a localized string key).
    let title: LocalizedStringKey
    /// The step's explanation (a localized string key).
    let detail: LocalizedStringKey

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: "\(number).circle.fill")
                .font(.title2)
                .foregroundStyle(.tint)
            VStack(alignment: .leading, spacing: 4) {
                Text(title).font(.headline)
                Text(detail).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

#Preview {
    SetupGuideView(buttonTitle: "Continue") {}
}
