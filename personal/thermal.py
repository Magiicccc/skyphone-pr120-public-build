"""Adapt PR 145's screen stream to device pressure without delaying input."""
from pathlib import Path


def _replace(source: str, old: str, new: str) -> str:
    if source.count(old) != 1:
        raise ValueError(f"Unexpected screen pipeline near {old[:64]!r}")
    return source.replace(old, new)


_POWER = """    // Sample on the existing frame pump. No timer or work while idle.
    private var nextPowerCheck = -Double.infinity
    private var normalInterval = 0.125
    private var stillInterval = 0.32

    mutating func refreshPower() {
        let info = ProcessInfo.processInfo
        let now = info.systemUptime
        guard now >= nextPowerCheck else { return }
        nextPowerCheck = now + 2
        setPower(thermal: info.thermalState, lowPower: info.isLowPowerModeEnabled)
    }

    mutating func setPower(thermal: ProcessInfo.ThermalState, lowPower: Bool) {
        switch thermal {
        case .nominal: normalInterval = lowPower ? 0.20 : 0.125
        case .fair: normalInterval = 0.20
        case .serious: normalInterval = 0.25
        case .critical: normalInterval = 1.0 / 3.0
        @unknown default: normalInterval = 0.25
        }
        stillInterval = normalInterval > 0.125 ? 0.40 : 0.32
    }

    mutating func shouldRender(_ stamp: Date, urgent: Bool) -> Bool {
        let interval = unchanged >= 3 ? stillInterval : normalInterval"""

_PAUSE = """    // Mutate only on the serial sample queue used for burst coalescing.
    private var paused = false
    func setPaused(_ value: Bool) {
        samples.async { [weak self] in
            guard let self else { return }
            self.paused = value
            if value { self.burst.invalidate() }
        }
    }
    private func flushBurst() {"""

_TESTS = """        let cases: [(ProcessInfo.ThermalState, Bool, TimeInterval, TimeInterval)] = [
            (.nominal, true, 0.15, 0.21),
            (.fair, false, 0.15, 0.21),
            (.serious, false, 0.21, 0.26),
            (.critical, true, 0.30, 0.34)
        ]
        for (state, lowPower, before, after) in cases {
            var budget = ScreenPacing()
            budget.setPower(thermal:state, lowPower:lowPower)
            precondition(budget.shouldRender(t, urgent:false))
            precondition(!budget.shouldRender(t+before, urgent:false))
            precondition(budget.shouldRender(t+after, urgent:false))
            for _ in 0..<3 { budget.rendered(duplicate:true) }
            precondition(!budget.shouldRender(t+after+0.35, urgent:false))
            precondition(budget.shouldRender(t+after+0.41, urgent:false))
            precondition(budget.shouldRender(t+after+0.42, urgent:true))
            precondition(!budget.shouldRender(t+after+0.42, urgent:true))
            budget.rendered(duplicate:false)
            budget.setPower(thermal:.nominal, lowPower:false)
            precondition(budget.shouldRender(t+after+0.56, urgent:false))
        }
        var pacing = ScreenPacing()"""


def apply(root: Path):
    app = root / "Examples/CellUseDemo"
    renderer = app / "SkydiveRenderer.swift"
    stream = app / "LiveDisplayCapture.swift"
    live = app / "GlideLive.swift"
    test = root / "Scripts/test-renderer.sh"

    render_swift = _replace(
        renderer.read_text(encoding="utf8"),
        """    mutating func shouldRender(_ stamp: Date, urgent: Bool) -> Bool {
        let interval = unchanged >= 3 ? 0.32 : 0.125""",
        _POWER,
    )
    capture_swift = _replace(
        stream.read_text(encoding="utf8"), "    func close() {",
        "    func setPaused(_ paused: Bool) { output?.setPaused(paused) }\n    func close() {",
    )
    capture_swift = _replace(capture_swift, "    private func flushBurst() {", _PAUSE)
    capture_swift = _replace(
        capture_swift,
        "        let source = CapturedPixels.buffer(CIImage(cvPixelBuffer:pixels))",
        """        // Keep stop, gap and first recovery proof even when explicitly paused.
        if paused && !needsProof { return }
        let source = CapturedPixels.buffer(CIImage(cvPixelBuffer:pixels))""",
    )
    live_swift = _replace(
        live.read_text(encoding="utf8"), "        if paused { paceScreenshots(false) }",
        """        if paused {
            displayCapture?.setPaused(false)
            paceScreenshots(false)
        }""",
    )
    live_swift = _replace(
        live_swift, "        paused = true\n        clearObservation()",
        "        paused = true\n        displayCapture?.setPaused(true)\n        clearObservation()",
    )
    live_swift = _replace(
        live_swift,
        "let fast = self.map { $0.feedback.pending != nil || Date() <= $0.shareAfter } ?? false",
        "let fast = self.map { !$0.paused && ($0.feedback.pending != nil || Date() <= $0.shareAfter) } ?? false",
    )
    live_swift = _replace(
        live_swift, "                    guard pacing.shouldRender(stamp,urgent:urgent) else { continue }",
        """                    // A periodic refresh keeps the last submitted frame within the input age limit.
                    let due = stamp.timeIntervalSince(frameTime) >= 1.0
                    pacing.refreshPower()
                    guard pacing.shouldRender(stamp,urgent:urgent || due) else { continue }""",
    )
    check = _replace(test.read_text(encoding="utf8"), "        var pacing = ScreenPacing()", _TESTS)
    for file, source in ((renderer, render_swift), (stream, capture_swift), (live, live_swift), (test, check)):
        file.write_bytes(source.encode("utf8"))
