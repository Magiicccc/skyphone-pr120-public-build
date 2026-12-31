"""Overlay for live UTF-8 text. The supervised probe and ASCII keys stay unchanged."""
from pathlib import Path

HERE = Path(__file__).resolve().parent

_RESOLVE = """
    // Resolve only bounded data whose size was declared up front. Require
    // every representation and the same version before writing anything.
    pub async fn complete_snapshot(&mut self, old: &mut PasteboardSnapshot) -> bool {
        let mut budget = 4 * 1024 * 1024usize;
        let mut requests = 0;
        for item in &old.items {
            for entry in &item.data {
                let size = match &entry.payload {
                    PasteboardPayload::Inline(data) => data.len(),
                    PasteboardPayload::Promised { size: Some(n) } if (0..=4194304).contains(n) => {
                        requests += 1;
                        *n as usize
                    },
                    _ => return false,
                };
                if size > budget || requests > 8 { return false; }
                budget -= size;
            }
        }
        for item in &mut old.items {
            for entry in &mut item.data {
                if let PasteboardPayload::Promised { size: Some(n) } = &entry.payload {
                    let Ok(Some(data)) = self.resolve(GENERAL_PASTEBOARD, item.index as i64, &entry.uti).await
                        else { return false; };
                    if data.len() != *n as usize { return false; }
                    entry.payload = PasteboardPayload::Inline(data);
                }
            }
        }
        old.can_restore()
    }
"""

def once(s, before, after):
    if s.count(before) != 1:
        raise ValueError(f"Unexpected text input source around {before[:64]!r}")
    return s.replace(before, after)


def between(s, head, tail, new):
    a = s.index(head)
    b = s.index(tail, a + len(head))
    return once(s, s[a:b], new)


def apply(root: Path):
    patches = root / "Patches"
    app = root / "Examples/CellUseDemo"
    targets = {}

    path = patches / "clipboard.rs"
    marker = "impl<R: ReadWrite> PasteboardServiceClient<R> {"
    targets[path] = once(path.read_text(encoding="utf8"), marker, marker + _RESOLVE)

    path = patches / "foreground.rs"
    s = between(path.read_text(encoding="utf8"), "async fn stage_text(", "// A single universal HID report",
                (HERE / "text_input_stage.rs").read_text(encoding="utf8").rstrip() + "\n\n")
    s = once(s, "        let down = edge(hid, key, ButtonState::Down).await;", """        // Keep Command down across the V press, even on a fast connection.
        if modifier == 0xe3 { tokio::time::sleep(Duration::from_millis(20)).await; }
        let down = edge(hid, key, ButtonState::Down).await;
        if modifier == 0xe3 && down.is_ok() {
            tokio::time::sleep(Duration::from_millis(24)).await;
        }""")
    s = once(s, "        down.and(up)", """        if modifier == 0xe3 && up.is_ok() {
            tokio::time::sleep(Duration::from_millis(16)).await;
        }
        down.and(up)""")
    targets[path] = once(s, "Do not change the Command-V path or replay input.", "Never replay input.")

    path = patches / "quick-launch.rs"
    s = once(path.read_text(encoding="utf8"),
             "if slot.0 != State::Registered || slot.2.is_some() { return 0; }", """// An app-launch outage does not imply a pasteboard outage.
        let paste_only = slot.0 == State::MissingService && matches!(&target, Target::Paste(_));
        if (slot.0 != State::Registered && !paste_only) || slot.2.is_some() { return 0; }""")
    s = once(s, "        if !present { return std::future::pending().await; }\n", "")
    s = once(s, "if client.is_none() {", "if present && client.is_none() {")
    s = once(s, "if r.created.elapsed() > Duration::from_millis(1200) {",
             """let pickup_ms = if matches!(&r.target, Target::Paste(_)) { 2300 } else { 1200 };
            if r.created.elapsed() > Duration::from_millis(pickup_ms) {""")
    # Staging has a shorter Swift deadline. Leave time for key-up and restoration.
    targets[path] = once(s, "let staged = timeout(Duration::from_secs(6),",
                         "let staged = timeout(Duration::from_secs(9),")

    path = app / "AppLink.swift"
    s = path.read_text(encoding="utf8")
    s = once(s, "    static func withStagedText(", """    enum PasteFailure: Error {
        case unavailable, protectedContent, boardChanged, unverified, timeout, keyUnconfirmed
    }

    static func withStagedText(""")
    s = between(s, "        guard id != 0 else", "        // Clearing the request",
                "        guard id != 0 else { throw PasteFailure.unavailable }\n")
    s = once(s, "launchGate.wait(until:ContinuousClock.now.advanced(by:.seconds(3)))",
             "launchGate.wait(until:ContinuousClock.now.advanced(by:.milliseconds(4500)))")
    targets[path] = between(s, "        guard skydive_launch_poll(id,false) == 1 else", "\n    }",
                            """        switch skydive_launch_poll(id,false) {
        case 1: break
        case 0: throw PasteFailure.timeout
        case -6: throw PasteFailure.protectedContent
        case -7: throw PasteFailure.boardChanged
        case -8: throw PasteFailure.unverified
        default: throw PasteFailure.unavailable
        }
        try await paste()""")

    path = app / "GlideDiagnostics.swift"
    marker = "case inputUnavailable, invalidAction, unsupported, deliveryFailed, contextChanged"
    s = once(path.read_text(encoding="utf8"), marker, marker + """
        case pasteUnavailable, pasteProtected, pasteChanged, pasteUnverified, pasteTimeout, pasteKey""")
    targets[path] = once(s, "            return result.rawValue", """            switch result {
            case .pasteProtected: return "原剪贴板无法完整备份，已保留原内容"
            case .pasteChanged: return "剪贴板内容变化，已取消粘贴"
            case .pasteUnverified: return "未能核对暂存文字，未发送粘贴键"
            case .pasteUnavailable: return "剪贴板服务未就绪或正忙"
            case .pasteTimeout: return "暂存超时，未发送粘贴键"
            case .pasteKey: return "粘贴键未确认，请检查输入框"
            default: return result.rawValue
            }""")

    path = app / "GlideLive.swift"
    s = between(path.read_text(encoding="utf8"), "                        try await PairedLauncher.withStagedText(text) {",
                "\n                    }\n                    try Task.checkCancellation()", """                        try await PairedLauncher.withStagedText(text) {
                            guard contextIsValid() else { throw PhoneInputDelivery.Failure.contextChanged }
                            do {
                                try await KeyRelease.send {
                                    try await device.command(.keyTap(.character("v"), modifiers: [.command]))
                                }
                            } catch is CancellationError {
                                throw CancellationError()
                            } catch {
                                throw PairedLauncher.PasteFailure.keyUnconfirmed
                            }
                        }""")
    marker = "                if let delivery = error as? PhoneInputDelivery.Failure {"
    s = once(s, marker, """                if let paste = error as? PairedLauncher.PasteFailure {
                    switch paste {
                    case .unavailable: issue = .pasteUnavailable
                    case .protectedContent: issue = .pasteProtected
                    case .boardChanged: issue = .pasteChanged
                    case .unverified: issue = .pasteUnverified
                    case .timeout: issue = .pasteTimeout
                    case .keyUnconfirmed: issue = .pasteKey
                    }
                }
""" + marker)
    targets[path] = once(s, "                    case .unsupported,\n                         .invalidAction where actionKind != .click:",
                         """                    case .pasteProtected:
                        display(SessionNote(.help,"原剪贴板无法完整备份。请先保留原内容，再复制一小段纯文字。"))
                    case .pasteKey:
                        display(SessionNote(.help,"请查看输入框，避免重复粘贴。"))
                    case .pasteChanged, .pasteTimeout, .pasteUnverified, .pasteUnavailable:
                        display(SessionNote(.help,"本次未发送粘贴键。具体原因可在会话时间线查看。"))
                    case .unsupported,
                         .invalidAction where actionKind != .click:""")
    for path, content in targets.items():
        path.write_bytes(content.encode("utf8"))
