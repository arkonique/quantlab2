import SwiftUI

@main
struct QuantLab2App: App {
    @StateObject private var workspace = Workspace()
    var body: some Scene {
        WindowGroup {
            WorkspaceView()
                .environmentObject(workspace)
                .preferredColorScheme(.dark)
                .tint(Color.mint)
        }
    }
}
