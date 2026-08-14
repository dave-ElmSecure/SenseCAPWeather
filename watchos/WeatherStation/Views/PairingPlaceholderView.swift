import SwiftUI

/// Shown in place of DashboardView until credentials have arrived from the
/// iPhone app over WatchConnectivity (see Connectivity/WatchConnectivityManager.swift).
/// Unlike ios/'s OnboardingView, this app has no form of its own to fall
/// back to — see Models/Credentials.swift's doc comment for why.
struct PairingPlaceholderView: View {
    var body: some View {
        VStack(spacing: 8) {
            Image(systemName: "iphone.and.arrow.forward")
                .font(.title2)
                .foregroundStyle(.secondary)
            Text("Open SenseCAP Weather on your iPhone to connect this watch.")
                .font(.footnote)
                .multilineTextAlignment(.center)
                .foregroundStyle(.secondary)
        }
        .padding()
    }
}

#Preview {
    PairingPlaceholderView()
}
