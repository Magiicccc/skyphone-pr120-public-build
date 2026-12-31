"""Run in the patched app checkout. Use --source-only on hosts without Swift."""
from pathlib import Path
import subprocess
import sys
import tempfile


def main() -> None:
    folder = Path("Examples/CellUseDemo")
    speech = folder / "SpokenReplies.swift"
    home = folder / "GlideHome.swift"
    code = speech.read_text(encoding="utf-8")
    assert home.read_text(encoding="utf-8").count("ChineseSpeechSettings(live: live)") == 1
    assert code.count("ChineseSpeech.utterance(") == 2
    assert "if speech.enabled && !speech.failed { speech.prepare() }" not in code
    assert "guard !live.active, phase == .active" in code
    assert ".onDisappear { stopPreview() }" in code
    assert "guard !failed, enabled, playbackID == id, lifecycle.accepts(session)" in code
    assert "AVSpeechSynthesisVoice(language: \"zh-CN\")" in code
    start = code.index("    func begin()")
    begin = code[start:code.index("    private func routeChanged", start)]
    assert "prepare()" not in begin and "startOutput(" not in begin
    say = code[code.index("    func say("):code.index("    private static func needsMandarin")]
    assert (say.index("Self.needsMandarin") < say.index("ReplyVoice.speaks(language)")
            < say.index("prepare()") < say.index("await preparation?.value")
            < say.index("startOutput(session)") < say.index("try await voice.sound"))
    if sys.argv[1:] == ["--source-only"]:
        print("Voice control source integration checked. Swift execution skipped.")
        return
    subprocess.run(["swiftc", "-frontend", "-parse", str(speech), str(home)], check=True)
    policy = code[code.index("enum ChineseSpeechOptions {"):code.index("@MainActor\nprivate enum ChineseSpeech")]
    test = policy + '''
for language in ["zh", "zh-CN", "zh-Hant-TW", "YUE-HK", "cmn-Hans"] {
    precondition(ChineseSpeechOptions.supports(language))
}
for language in ["", "en-US", "ja-JP", "fr-FR", "es-ES", "hi-IN", "zho-X"] {
    precondition(!ChineseSpeechOptions.supports(language))
}
precondition(ChineseSpeechOptions.speed(nil) == 1)
precondition(ChineseSpeechOptions.speed(.nan) == 1)
precondition(ChineseSpeechOptions.speed(1.15) == 1.15)
precondition(ChineseSpeechOptions.speed(0.5) == 0.7)
precondition(ChineseSpeechOptions.speed(2) == 1.3)
print("Chinese language selection and rate limits passed")
'''
    with tempfile.TemporaryDirectory() as out:
        file = Path(out) / "main.swift"
        file.write_text(test, encoding="utf-8")
        subprocess.run(["swift", str(file)], check=True)


if __name__ == "__main__":
    main()
