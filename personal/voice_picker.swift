enum ChineseSpeechOptions {
    static let identifierKey = "glide.chineseVoice"
    static let speedKey = "glide.chineseRate"

    static func supports(_ language: String) -> Bool {
        let code = language.lowercased().split(separator: "-").first
        return code == "zh" || code == "yue" || code == "cmn"
    }

    static func speed(_ value: Double?) -> Double {
        guard let value, value.isFinite else { return 1 }
        return min(1.3, max(0.7, value))
    }
}

@MainActor
private enum ChineseSpeech {
    static func utterance(_ text: String) -> AVSpeechUtterance? {
        let prefs = UserDefaults.standard
        let id = prefs.string(forKey: ChineseSpeechOptions.identifierKey) ?? ""
        let selected = id.isEmpty ? nil : AVSpeechSynthesisVoice(identifier: id)
        let preferred = selected.flatMap { ChineseSpeechOptions.supports($0.language) ? $0 : nil }
        guard let voice = preferred ?? AVSpeechSynthesisVoice(language: "zh-CN") else { return nil }
        let line = AVSpeechUtterance(string: text)
        line.voice = voice
        let value = prefs.object(forKey: ChineseSpeechOptions.speedKey) as? Double
        line.rate = AVSpeechUtteranceDefaultSpeechRate * Float(ChineseSpeechOptions.speed(value))
        return line
    }
}

@MainActor
struct ChineseSpeechSettings: View {
    let live: GlideLive
    @Environment(\.scenePhase) private var phase
    @AppStorage(ChineseSpeechOptions.identifierKey) private var voiceID = ""
    @AppStorage(ChineseSpeechOptions.speedKey) private var speed = 1.0
    @State private var voices: [AVSpeechSynthesisVoice] = []
    @State private var preview: AVSpeechSynthesizer?
    @State private var unavailable = false

    private func refresh() {
        voices = AVSpeechSynthesisVoice.speechVoices()
            .filter { ChineseSpeechOptions.supports($0.language) }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
        unavailable = false
    }

    private func detail(_ voice: AVSpeechSynthesisVoice) -> String {
        var fields = [Locale(identifier: "zh-Hans").localizedString(forIdentifier: voice.language) ?? voice.language]
        if voice.gender == .male { fields.append("男声") }
        if voice.gender == .female { fields.append("女声") }
        if voice.quality == .enhanced { fields.append("增强") }
        if voice.quality == .premium { fields.append("优质") }
        return fields.joined(separator: " · ")
    }

    private func stopPreview() {
        preview?.stopSpeaking(at: .immediate)
        preview = nil
    }

    private func listen() {
        guard !live.active, phase == .active else { return }
        stopPreview()
        guard let line = ChineseSpeech.utterance("你好，这就是我朗读中文回复时的声音。") else {
            unavailable = true
            return
        }
        unavailable = false
        let synth = AVSpeechSynthesizer()
        synth.usesApplicationAudioSession = false
        preview = synth
        synth.speak(line)
    }

    private func option(_ id: String, _ title: String, detail: String? = nil) -> some View {
        Button {
            stopPreview()
            unavailable = false
            voiceID = id
        } label: {
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text(title).foregroundStyle(.primary)
                    if let detail { Text(detail).font(.footnote).foregroundStyle(.secondary) }
                }
                Spacer()
                if id == voiceID { Image(systemName: "checkmark").foregroundStyle(Color.accentColor) }
            }.contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(id == voiceID ? .isSelected : [])
    }

    var body: some View {
        Form {
            Section {
                HStack {
                    Text("语速")
                    Slider(value: $speed, in: 0.7...1.3, step: 0.05)
                        .accessibilityLabel("中文语速")
                    Text(speed, format: .percent.precision(.fractionLength(0))).monospacedDigit()
                }
                Button(action: listen) { Label("试听", systemImage: "speaker.wave.2") }
                    .disabled(live.active)
                if live.active { Text("请结束会话后再试听。").font(.footnote) }
                if unavailable { Text("未找到中文声音，请先在 iPhone 设置中下载。").font(.footnote) }
                Button("恢复默认") {
                    stopPreview()
                    voiceID = ""
                    speed = 1
                    unavailable = false
                }
            } footer: {
                Text("会话中打开「朗读回复」后，中文回复将使用这里的声音和语速。")
            }
            Section {
                option("", "系统默认普通话")
                if !voiceID.isEmpty && !voices.contains(where: { $0.identifier == voiceID }) {
                    Text("已选声音暂不可用，自动改用系统默认普通话。").font(.footnote)
                }
                ForEach(voices, id: \.identifier) { voice in
                    option(voice.identifier, voice.name, detail: detail(voice))
                }
            } header: {
                Text("中文声音")
            } footer: {
                Text("可在 iPhone「设置 → 辅助功能 → 阅读与朗读 → 声音」中下载更多中文声音。")
            }
        }
        .navigationTitle("中文朗读")
        .onAppear { refresh() }
        .onDisappear { stopPreview() }
        .onChange(of: phase) { _, newValue in
            if newValue == .active { refresh() } else { stopPreview() }
        }
        .onChange(of: live.active) { _, active in if active { stopPreview() } }
        .onChange(of: speed) { _, _ in stopPreview() }
    }
}
