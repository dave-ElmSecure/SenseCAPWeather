import SwiftUI

/// The Settings screen's "About" page: the app's name, version and build,
/// and that it's open source, with a link to its source code on GitHub.
/// Mirrors ios/SenseCAP_Weather/Views/AboutView.swift, without the
/// iOS-only inline title style.
struct AboutView: View {
    /// The project's GitHub repository, opened by "View the Source on GitHub".
    static let repositoryURL = URL(string: "https://github.com/dave-ElmSecure/SenseCAPWeather")!

    /// The marketing version (CFBundleShortVersionString, e.g. "1.0.0"),
    /// or "?" if the Info.plist has none.
    private var version: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"
    }

    /// The build number (CFBundleVersion, e.g. "1"), or "?" if the Info.plist has none.
    private var build: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "?"
    }

    var body: some View {
        List {
            Section {
                VStack(spacing: 8) {
                    Image(systemName: "cloud.sun.fill")
                        .font(.system(size: 48))
                        .symbolRenderingMode(.hierarchical)
                        .foregroundStyle(.tint)
                    Text("SenseCAP Weather")
                        .font(.title2.bold())
                    Text("Version \(version) (\(build))")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .textSelection(.enabled)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)
            }
            .listRowBackground(Color.clear)

            Section {
                Text("SenseCAP Weather is open source, released under the MIT License. Its source code, for every platform it runs on, is on GitHub.")
                Link(destination: Self.repositoryURL) {
                    Label("View the Source on GitHub", systemImage: "chevron.left.forwardslash.chevron.right")
                }
            } header: {
                Text("Open Source")
            }
        }
        .navigationTitle("About")
    }
}

#Preview {
    NavigationStack { AboutView() }
}
