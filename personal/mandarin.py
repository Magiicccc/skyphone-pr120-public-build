"""Add system Mandarin speech to the pinned SkyPhone test build before localization."""
from hashlib import sha256
from pathlib import Path


_SOURCES = {
    "d831efe2e15c2754e3da91f7de80908481d8ae783e0b5f5ddf15b5dfffa70ba9",  # TestFlight 122
    "90b64194ae3bf2c9d024853a528fbf9570c04939ecccca23b39e3fb276802890",  # PR 120 on 116
}

_ROUTE = r'''        // System speech can play even while the other voices are downloading.
        if enabled, let current = lifecycle.session, Self.needsMandarin(reply) {
            if let chinese = policy.next(reply, now: ProcessInfo.processInfo.systemUptime) {
                sayMandarin(chinese, session: current, mute: mute)
            }
            return
        }
'''

_MANDARIN = r'''    private static func needsMandarin(_ reply: String) -> Bool {
        let text = reply.prefix(500)
        let han = text.unicodeScalars.contains { (0x3400...0x9FFF).contains($0.value) }
        let kana = text.unicodeScalars.contains { (0x3040...0x30FF).contains($0.value) }
        if han && !kana { return true }
        return Locale.current.language.languageCode?.identifier == "zh"
            && text.contains(where: \.isNumber) && !text.contains(where: \.isLetter)
    }

    private func sayMandarin(_ text: String, session: UUID, mute: @escaping @MainActor (Bool) -> Void) {
        interrupt()
        let id = playbackID
        turn = Task { @MainActor in
            do { try await Task.sleep(for: .milliseconds(200)) } catch { return }
            guard enabled, playbackID == id, lifecycle.accepts(session),
                  AVAudioSession.sharedInstance().category == .playAndRecord,
                  let chinese = AVSpeechSynthesisVoice(language: "zh-CN") else { return }

            // Keep the microphone interruption short when sound can feed back.
            let onSpeaker = suppressesMic
            var line = text
            if onSpeaker && text.count > 20 {
                if let end = text.firstIndex(where: { "。！？\n".contains($0) }),
                   text[...end].count <= 20 {
                    line = String(text[...end])
                } else {
                    line = "请在应用中查看完整回复。"
                }
            }
            let utterance = AVSpeechUtterance(string: line)
            utterance.voice = chinese
            let synth = AVSpeechSynthesizer()
            synth.usesApplicationAudioSession = true
            mandarin = synth
            if onSpeaker {
                speakerMuted = true
                mute(true)
                unmute = { mute(false) }
            }
            playing = true
            let started = ProcessInfo.processInfo.systemUptime
            synth.speak(utterance)
            // Poll on the main actor. A route change or cancellation can drop delegate callbacks.
            do {
                repeat {
                    try await Task.sleep(for: .milliseconds(100))
                    let elapsed = ProcessInfo.processInfo.systemUptime - started
                    if elapsed >= (onSpeaker ? 5.0 : 150.0) { break }
                    if elapsed >= 0.4 && !synth.isSpeaking {
                        try await Task.sleep(for: .milliseconds(250))
                        break
                    }
                } while playbackID == id && lifecycle.accepts(session)
            } catch { }
            if playbackID == id { interrupt() }
        }
    }

'''


def apply(root: Path) -> None:
    source = root / "Examples/CellUseDemo/SpokenReplies.swift"
    raw = source.read_bytes()
    if sha256(raw).hexdigest() not in _SOURCES or source.is_symlink():
        raise ValueError("Unexpected SpokenReplies.swift revision")
    code = raw.decode("utf-8")

    def replace(before, after):
        nonlocal code
        if code.count(before) != 1:
            raise ValueError(f"Unexpected occurrence count for {before!r}")
        code = code.replace(before, after)

    replace("    @ObservationIgnored private var turn:",
            "    @ObservationIgnored private var mandarin: AVSpeechSynthesizer?\n"
            "    @ObservationIgnored private var turn:")
    guard = "        guard enabled, progress == nil, !failed, let session"
    replace(guard, _ROUTE + guard)
    replace("    private func schedule(", _MANDARIN + "    private func schedule(")
    replace("        player?.stop()", "        mandarin?.stopSpeaking(at: .immediate)\n"
            "        mandarin = nil\n"
            "        player?.stop()")
    source.write_bytes(code.encode("utf-8"))
