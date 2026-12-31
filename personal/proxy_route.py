"""Extend the localized automatic-proxy route without changing its Keychain item."""
from pathlib import Path


KINDS = '''enum ProxyKind: String, Codable, CaseIterable, Sendable {
    case trojan = "Trojan", http = "HTTP", socks5 = "SOCKS5"

    var defaultPort: UInt16 {
        switch self {
        case .trojan: 443
        case .http: 8080
        case .socks5: 1080
        }
    }
}

'''

FIELDS = '''    var kind: ProxyKind = .trojan
    var username = ""

    private enum CodingKeys: String, CodingKey {
        case enabled, host, port, password, sni, kind, username
    }
'''

VALIDATION = '''        guard Self.validHost(host), port != 0 else { throw TrojanFailure.invalid }
        if kind == .trojan {
            guard username.isEmpty, !password.isEmpty, password.utf8.count <= 4096,
                  sni.isEmpty || Self.validHost(sni) else { throw TrojanFailure.invalid }
            return
        }

        let limit = kind == .socks5 ? 255 : 4096
        guard sni.isEmpty, username.isEmpty == password.isEmpty,
              username.utf8.count <= limit, password.utf8.count <= limit,
              username.rangeOfCharacter(from: .controlCharacters) == nil,
              password.rangeOfCharacter(from: .controlCharacters) == nil,
              kind != .http || !username.contains(":") else { throw TrojanFailure.invalid }'''

DECODER = '''extension TrojanProfile {
    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        enabled = try values.decode(Bool.self, forKey: .enabled)
        host = try values.decode(String.self, forKey: .host)
        port = try values.decode(UInt16.self, forKey: .port)
        password = try values.decode(String.self, forKey: .password)
        sni = try values.decode(String.self, forKey: .sni)
        // Only legacy Trojan records omit both fields. Reject incomplete new records.
        if values.contains(.kind) || values.contains(.username) {
            kind = try values.decode(ProxyKind.self, forKey: .kind)
            username = try values.decode(String.self, forKey: .username)
        }
    }
}

'''

ROUTE = '''        var relay: TrojanRelay?
        defer { relay?.stop() }
        var proxy: ProxyConfiguration
        switch profile.kind {
        case .trojan:
            let local: TrojanRelay
            do { local = try TrojanRelay(profile) } catch { throw TrojanFailure.listener }
            relay = local
            proxy = try await local.start()
        case .http, .socks5:
            guard let port = NWEndpoint.Port(rawValue: profile.port) else { throw TrojanFailure.invalid }
            let endpoint = NWEndpoint.hostPort(host: NWEndpoint.Host(profile.host), port: port)
            proxy = profile.kind == .http
                ? ProxyConfiguration(httpCONNECTProxy: endpoint, tlsOptions: nil)
                : ProxyConfiguration(socksv5Proxy: endpoint)
            if !profile.username.isEmpty {
                proxy.applyCredential(username: profile.username, password: profile.password)
            }
        }
        proxy.allowFailover = false'''


def apply(root: Path) -> None:
    path = root / "Examples/CellUseDemo/TrojanRoute.swift"
    source = path.read_text(encoding="utf-8")

    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f"Unexpected TrojanRoute.swift context: {old!r}")
        source = source.replace(old, new)

    replace("请检查 Trojan 服务器地址、端口、密码以及选填的 TLS 服务器名称。",
            "请检查代理地址、端口和认证信息。HTTP 和 SOCKS5 的用户名和密码需同时填写或同时留空。")
    replace("代理连接失败。请检查节点、密码和 TLS 服务器名称。",
            "代理连接失败。请检查代理类型、地址、端口和认证信息。使用 Trojan 时还需检查 TLS 服务器名称。")
    profile = "struct TrojanProfile: Codable, Sendable {"
    replace(profile, KINDS + profile)
    sni = '    var sni = ""\n'
    replace(sni, sni + FIELDS)
    replace('''        guard Self.validHost(host), port != 0, !password.isEmpty, password.utf8.count <= 4096,
              sni.isEmpty || Self.validHost(sni) else { throw TrojanFailure.invalid }''', VALIDATION)
    vault = "/// One device-only keychain item."
    replace(vault, DECODER + vault)
    replace("Every call owns its listener, port, secret and connection pool. A VPN",
            "Every call owns its connection pool and any local Trojan relay. A VPN")
    replace('''        let relay: TrojanRelay
        do { relay = try TrojanRelay(profile) } catch { throw TrojanFailure.listener }
        defer { relay.stop() }''', ROUTE)
    replace("config.proxyConfigurations = [try await relay.start()]", "config.proxyConfigurations = [proxy]")
    path.write_bytes(source.encode("utf-8"))
