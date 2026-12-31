"""Apply after Mandarin support and localization to the disposable device sources."""
from pathlib import Path


def _once(code: str, old: str, new: str) -> str:
    if code.count(old) != 1:
        raise ValueError(f"Expected one voice anchor: {old!r}")
    return code.replace(old, new)


def apply(root: Path) -> None:
    folder = root / "Examples/CellUseDemo"
    speech, home = folder / "SpokenReplies.swift", folder / "GlideHome.swift"
    if speech.is_symlink() or home.is_symlink():
        raise ValueError("Expected regular app sources")
    code = speech.read_text(encoding="utf-8")
    settings = home.read_text(encoding="utf-8")
    anchor = "                    NavigationLink { SessionNotifications() } label: {"
    settings = _once(settings, anchor, '''                    NavigationLink { ChineseSpeechSettings(live: live) } label: {
                        settingLabel("中文朗读", icon: "speaker.wave.2.fill", color: .indigo)
                    }
''' + anchor)

    # Keep the microphone guard, cancellation and speaker time limits around Mandarin.
    code = _once(code, '''AVAudioSession.sharedInstance().category == .playAndRecord,
                  let chinese = AVSpeechSynthesisVoice(language: "zh-CN") else { return }''',
                 'AVAudioSession.sharedInstance().category == .playAndRecord else { return }')
    code = _once(code, '''            let utterance = AVSpeechUtterance(string: line)
            utterance.voice = chinese''',
                 '            guard let utterance = ChineseSpeech.utterance(line) else { return }')

    # No model downloads, warm-up or idle player until the first supported foreign reply.
    code = _once(code, '''        if on { prepare() }
        else {''', '''        if !on {''')
    code = _once(code, '''        prepare()
        let session = lifecycle.start()''', '        let session = lifecycle.start()')
    code = _once(code, '\n        startOutput(session)\n    }', '\n    }')
    code = _once(code, '            self?.startOutput(session)',
                 '            if let self, self.engine != nil { self.startOutput(session) }')
    code = _once(code, '''        guard enabled, progress == nil, !failed, let session = lifecycle.session else { return }
        startOutput(session)
        guard engine?.isRunning == true, let player else { return }''',
                 '        guard enabled, !failed, let session = lifecycle.session else { return }')
    code = _once(code, '''        guard ReplyVoice.speaks(language) else { return }
        interrupt()''',
                 '''        guard ReplyVoice.speaks(language) else { return }
        interrupt()
        prepare()''')
    code = _once(code, '                var samples = try await voice.sound(for:text,language:language)',
                 '''                await preparation?.value
                try Task.checkCancellation()
                guard !failed, enabled, playbackID == id, lifecycle.accepts(session) else { return }
                startOutput(session)
                guard engine?.isRunning == true, let player else { return }
                var samples = try await voice.sound(for:text,language:language)''')
    code = _once(code, '''        }.frame(maxWidth:340).padding(.bottom,16).task {
            if speech.enabled && !speech.failed { speech.prepare() }
        }''', '        }.frame(maxWidth:340).padding(.bottom,16)')
    code = _once(code, '        lifecycle.end()', '''        lifecycle.end()
        if progress != nil {
            preparation?.cancel()
            preparation = nil
            progress = nil
        }''')
    template = Path(__file__).with_suffix(".swift").read_text(encoding="utf-8")
    speech.write_bytes((code.rstrip() + "\n\n" + template.rstrip() + "\n").encode())
    home.write_bytes(settings.encode())
