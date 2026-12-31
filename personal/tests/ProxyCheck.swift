import Foundation

// Exercise the exact request path used by the settings screen, on local peers only.
@main
struct ProxyCheck {
    @MainActor static func main() async throws {
        let old = Data(#"{"enabled":true,"host":"example.test","port":443,"password":"fixture","sni":""}"#.utf8)
        let restored = try JSONDecoder().decode(TrojanProfile.self, from: old)
        try restored.validate()
        precondition(restored.kind == .trojan && restored.username.isEmpty)
        let args = CommandLine.arguments
        var node = TrojanProfile()
        node.enabled = true
        node.kind = ProxyKind(rawValue: args[1])!
        node.host = "127.0.0.1"
        node.port = UInt16(args[2])!
        if args[3] == "auth" {
            node.username = "unit"
            node.password = "test"
        }
        try node.validate()
        let saved = try JSONEncoder().encode(node)
        let read = try JSONDecoder().decode(TrojanProfile.self, from: saved)
        precondition(read.kind == node.kind && read.username == node.username && read.password == node.password)
        var invalid = node
        invalid.username = "missing-password"
        invalid.password = ""
        do {
            try invalid.validate()
            fatalError("Incomplete proxy credentials accepted")
        } catch TrojanFailure.invalid {}
        do {
            _ = try await TrojanRoute.test(read, host: "chatgpt.com")
            fatalError("Loopback peer cannot establish a trusted TLS session")
        } catch TrojanFailure.connection {}
    }
}
