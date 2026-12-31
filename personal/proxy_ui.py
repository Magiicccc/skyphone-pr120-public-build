"""Extend the localized 122 proxy form without changing its Keychain or test flow."""
from pathlib import Path


_SELECT_KIND = '''    private var computerProxy: (host: String, port: String)? {
        guard let preset = Bundle.main.object(forInfoDictionaryKey: "SkyPhoneHTTPPreset") as? [String: String],
              let host = preset["host"]?.trimmingCharacters(in: .whitespacesAndNewlines), !host.isEmpty,
              let port = preset["port"]?.trimmingCharacters(in: .whitespacesAndNewlines), !port.isEmpty
        else { return nil }
        return (host, port)
    }

    private func selectKind(_ kind: ProxyKind) {
        guard kind != profile.kind, testing == nil else { return }
        drafts[profile.kind] = (profile, port)
        let previous = drafts.removeValue(forKey: kind)
        var next = previous?.profile ?? TrojanProfile()
        next.kind = kind
        next.enabled = profile.enabled
        next.port = previous?.profile.port ?? kind.defaultPort
        profile = next
        port = previous?.port ?? String(next.port)
        feedback = ""
    }

'''

_FIELDS = r'''                    Section {
                        Picker("代理类型", selection: Binding(get: { profile.kind }, set: selectKind)) {
                            ForEach(ProxyKind.allCases, id: \.self) { kind in
                                Text(verbatim: kind.rawValue).tag(kind)
                            }
                        }
                        .pickerStyle(.segmented)
                        .accessibilityLabel("代理类型")
                    }
                    .disabled(testing != nil)
                    Section {
                        if profile.kind == .http, let preset = computerProxy {
                            Button("填入电脑代理") {
                                profile.host = preset.host
                                port = preset.port
                                profile.username = ""
                                profile.password = ""
                                feedback = ""
                            }
                        }
                        TextField("服务器域名或 IP 地址", text: $profile.host)
                            .keyboardType(.URL)
                        TextField("端口", text: $port).keyboardType(.numberPad)
                        if profile.kind == .trojan {
                            SecureField("Trojan 密码", text: $profile.password)
                                .textContentType(nil)
                            TextField("TLS 服务器名称（可选）", text: $profile.sni)
                                .keyboardType(.URL)
                        } else {
                            TextField("代理用户名（可选）", text: $profile.username)
                                .textContentType(nil)
                            SecureField("代理密码（可选）", text: $profile.password)
                                .textContentType(nil)
                        }
                    } header: {
                        switch profile.kind {
                        case .trojan: Text("Trojan · 通过 TLS 传输 TCP")
                        case .http: Text("HTTP · CONNECT")
                        case .socks5: Text("SOCKS5")
                        }
                    } footer: {
                        VStack(alignment: .leading, spacing: 6) {
                            if profile.kind == .trojan {
                                Text("请填写单个节点的信息，不要填写订阅链接。如果证书域名与服务器地址不同，请在“TLS 服务器名称”中填写证书域名作为 SNI。")
                            } else {
                                if profile.kind == .http, computerProxy != nil {
                                    Text("电脑代理无需认证。填入时会清空当前用户名和密码，不会自动保存。")
                                }
                                Text("服务器只填域名或 IP 地址，省略 http:// 等前缀。端口单独填写。")
                                Text("无需认证时，用户名和密码都留空。需要认证时请同时填写。代理凭据可能明文传输，请仅在可信网络中使用。")
                            }
                            Text("保存会用当前节点替换钥匙串中原有的节点。关闭代理后会保留已存的节点。")
                        }
                    }
                    .id(profile.kind)
'''


def apply(root: Path) -> None:
    path = root / "Examples/CellUseDemo/TrojanSettings.swift"
    code = path.read_text(encoding="utf-8")

    def replace(old, new):
        nonlocal code
        if code.count(old) != 1:
            raise ValueError(f"Unexpected proxy settings anchor: {old[:70]}")
        code = code.replace(old, new)

    replace('    @State private var port = "443"',
            '''    @State private var port = String(ProxyKind.trojan.defaultPort)
    @State private var drafts: [ProxyKind: (profile: TrojanProfile, port: String)] = [:]''')
    anchor = "    private func draft() throws -> TrojanProfile {"
    replace(anchor, _SELECT_KIND + anchor)
    replace("        node.sni = node.sni.trimmingCharacters(in: .whitespacesAndNewlines)",
            '''        if node.kind == .trojan {
            node.username = ""
            node.sni = node.sni.trimmingCharacters(in: .whitespacesAndNewlines)
        } else {
            node.sni = ""
        }''')
    first = code.index('                    Section {\n                        TextField("服务器域名或 IP 地址"')
    last = code.index('                    .privacySensitive()', first)
    replace(code[first:last], _FIELDS)
    replace("移除已保存的 Trojan 节点并恢复使用系统网络设置吗？",
            "移除已保存的代理节点并恢复使用系统网络设置吗？")
    replace("测试不会保存设置，也不会发送账号凭据。",
            "测试不会保存设置，也不会发送 ChatGPT 账号凭据。若填写了代理凭据，测试会使用它们连接代理。")
    replace('        .onChange(of: profile.password) { feedback = "" }',
            '''        .onChange(of: profile.username) { feedback = "" }
        .onChange(of: profile.password) { feedback = "" }''')
    path.write_bytes(code.encode("utf-8"))
