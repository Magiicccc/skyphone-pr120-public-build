#!/usr/bin/env python3
"""Adapt a clean, disposable copy of ballonzeng/skydive-ios @ 443e657 for a Personal Team.

Run before XcodeGen, custom bundle names and signing. Keep the final bundle ID
in sync with the background task wildcard when re-signing the unsigned app.
"""
import argparse
import hashlib
import plistlib
from pathlib import Path

APP = "Examples/CellUseDemo/"
TUNNEL = "Sources/CellUseTunnel/"
CONTROLLER = TUNNEL + "CellUseTunnelController.swift"
ACTIVITY = APP + "SessionActivity.swift"

# Pin edited files and the route, login, signing and first-frame code we depend on.
PINS = {
    "project.yml": "79e1b88fe21bbb4a73690341f59b11d3a5323e93d348b9504461d55502b7d0b5",
    "Package.swift": "29f1cf35fc9c61e434bab5d5b8a486564c865312b7c4d44de54ec3873045f403",
    "Config/Info.plist": "5f858af6e783866f531da1ee1845e93b73e3158f0ba054af011c73a2d0216e99",
    "Examples/SharedBrand/SkydiveAttributes.swift": "92070320f8c7011164580c1372479126f7ec0b793f39bf21d293e40ffb9e8237",
    CONTROLLER: "dcfdeca86fff1dd4f004141f43f21183484d335be56825181f2be5898c7531d6",
    TUNNEL + "ExistingLocalRoute.swift": "5d6a6321c54aa6b381b44986f0ee04d9141aaaeffe788acc862d70c87ca0f11c",
    TUNNEL + "TunnelConfiguration.swift": "e20806e833a805e1f3dc09f86830e47c4400b0c9ed63af41c0eeb8e1d147c14d",
    APP + "PhoneSetup.swift": "8efb4b69c4c1c3d1a7037c1d044b4291d348a6df170d99132d0fe7c49a03ea2c",
    APP + "GlideReconnect.swift": "d12ea6970b9f277f1f619ebf68506c4750011549ef88a5c2f783d2a6a47543bd",
    APP + "GlideLive.swift": "c504a9c44ca3ee387e9d086f8271352e09e055281ecfbd5d835d40d3094c7380",
    APP + "SessionNotifications.swift": "74ae66e71b654e3c8ef602f8a61c4d8f692938b6ff9c41f5da90cd85e49f5741",
    ACTIVITY: "96b5663638692e6733f56d50eb1af58f8d7adcf2a68f3cfdbc82d3e4cdd80499",
    APP + "BrowserLogin.swift": "d9922cb56dc8da6c984872f7802a748d3eb31a8cc62876b811ac2b963fb6cc49",
    APP + "GlideAccount.swift": "62522bfe0e04de3357b7b864dafc7e808ff94142e11ef4f643099ae08a9906f6",
    APP + "ProbeModel.swift": "4f62e990933eb01fe405386a920c8d237c2ddfa5d922ddd3e74225bfc87d785b",
    "Scripts/configure-background-identifier.py": "eab96ff11b4ff4cba2a61e70f35b81a033f853730378aa91e32c46553456ae88",
    "Patches/png-input-loop.rs": "ede3f5c01a75baa926182f890ee31183bc35167d98cdbc505d0375c68562df40",
}

# Retain the interface shared by the Swift package, app and reconnect flow.
# Never create, load, start or stop a VPN profile. ExistingLocalRoute verifies
# both the actual interface and a round trip. Native device pairing still runs.
EXTERNAL = """#if os(iOS)
import Foundation
import NetworkExtension

@MainActor
public final class CellUseTunnelController {
    public let providerBundleIdentifier: String
    public let manualStartGeneration: UInt64 = 0
    private var sharedRoute: ExistingLocalRoute.Route?
    private var busy = false
    private var cancelled = false

    public init(providerBundleIdentifier: String) {
        self.providerBundleIdentifier = providerBundleIdentifier
    }

    public var usingExistingRoute: Bool { sharedRoute != nil }
    public var status: NEVPNStatus {
        guard let sharedRoute else { return .invalid }
        return ExistingLocalRoute.current() == sharedRoute ? .connected : .disconnected
    }

    public func connect(configuration: TunnelConfiguration = .standard,
                        displayName: String = "External local connection",
                        confirmSwitch: @MainActor () async -> Bool = { false }) async throws {
        guard !busy else { throw TunnelError.operationInProgress }
        guard configuration == .standard else { throw TunnelError.invalidConfiguration }
        busy = true
        cancelled = false
        sharedRoute = nil
        defer { busy = false }
        // Give an external tunnel one bounded retry while it settles.
        for attempt in 0..<2 {
            try checkCancellation()
            let route = await ExistingLocalRoute.verify()
            try checkCancellation()
            if let route, ExistingLocalRoute.current() == route {
                sharedRoute = route
                return
            }
            if attempt == 0 { try await Task.sleep(for: .milliseconds(250)) }
        }
        throw TunnelError.connectionStopped
    }

    private func checkCancellation() throws {
        try Task.checkCancellation()
        if cancelled { throw CancellationError() }
    }

    public func disconnect() {
        cancelled = true
        sharedRoute = nil
    }

    // Neither automatic recovery path owns an external provider.
    public func recoverInterruptedStart() async throws -> Bool {
        try checkCancellation()
        return false
    }

    public func renewStalledRoute(until deadline: ContinuousClock.Instant,
                                  eligible: @MainActor () -> Bool) async throws -> Bool {
        try checkCancellation()
        return false
    }
}
#endif
"""


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one occurrence of {old!r}")
    return source.replace(old, new)


def adapt(root):
    original = {}
    for name, expected in PINS.items():
        path = root / name
        if path.resolve(strict=True) != path or path.stat().st_nlink != 1:
            raise ValueError(f"Expected a regular file in the source copy: {name}")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Expected clean 443e657 source: {name}")
        original[name] = raw.decode("utf-8")

    files = original.copy()

    def replace(name, old, new):
        files[name] = once(files[name], old, new)

    # XcodeGen targets, links and app capabilities. Keep the routing library.
    spec = files["project.yml"]
    start = spec.index("  GlideTunnel:\n")
    end = spec.index("  CellUseDemo:\n", start)
    files["project.yml"] = spec[:start] + spec[end:]
    for target in ("GlideTunnel", "SkydiveActivity"):
        replace("project.yml", f"      - target: {target}\n        embed: true\n", "")
    replace("project.yml", "        CODE_SIGN_ENTITLEMENTS: Config/SkyPhone.entitlements\n", "")
    replace("Package.swift", '.target(name: "CellUseTunnel")',
            '.target(name: "CellUseTunnel", exclude: ["CellUsePacketTunnelProvider.swift"])')
    files[CONTROLLER] = EXTERNAL

    # Leave the TestFlight app's Live Activity reply links with the original app.
    replace("Config/Info.plist", "<string>skydive</string>", "<string>skyphonepr120</string>")
    replace("Examples/SharedBrand/SkydiveAttributes.swift",
            "skydive://read-reply", "skyphonepr120://read-reply")
    for key in ("NSSupportsLiveActivities", "NSSupportsLiveActivitiesFrequentUpdates"):
        replace("Config/Info.plist", f"  <key>{key}</key><true/>\n", "")
    # Keep normal session banners, unread tracking, voice and in-app replies.
    # Tell the reply pipeline that no Live Activity accepted the notification.
    src = files[ACTIVITY]
    title = src[src.index("    static func alertTitle("):src.index("    private static func alertConfiguration(")]
    files[ACTIVITY] = """@MainActor final class SessionActivity {
""" + title + """    static func clearPreviousSessions() {}
    func setBackgrounded(_ value: Bool) {}
    func start() {}
    func ensureActive() {}
    func setMissedUpdate(_ missed: Bool) {}
    func update(_ phase: SkydiveAttributes.Phase) {}
    func setIssue(_ issue: ControlIssue?) {}
    func requestReply(_ note: SessionNote) -> Bool { false }
    func end(issue: ControlIssue? = nil) {}
}
"""
    live = APP + "GlideLive.swift"
    notices = APP + "SessionNotifications.swift"
    for name in (live, notices):
        replace(name, "content.interruptionLevel = .timeSensitive", "content.interruptionLevel = .active")
    replace(notices, " Turn this off for Live Activity alerts only.", "")
    replace(notices, "You can turn off Session notifications to use Live Activity alerts.",
            "Check notification permissions in Settings.")
    replace(live, "SkyPhone’s local VPN may replace another VPN. Try a network where ChatGPT works without one.",
            "Keep the external local route active and check ChatGPT access on this network.")

    setup = APP + "PhoneSetup.swift"
    retry = "Connect LocalDevVPN or enable Include Routes 10.7.0.1/32 in Shadowrocket, reconnect it, then retry."
    replace(setup, "SkyPhone needs a local connection for phone control. Resume setup to review the VPN request.", retry)
    replace(setup, '"VPN configuration","Tap Allow if asked to set up local phone control."',
            '"External VPN","Connect LocalDevVPN first (Device IP 10.7.0.1/32, Tunnel IP 10.7.1.1/32). '
            'Or use Shadowrocket with Include Routes 10.7.0.1/32 enabled."')
    replace(setup, "SkyPhone couldn’t connect. Join a network in Settings → Wi-Fi, then tap Try again. Tap Allow if asked to add the VPN.",
            "Join Wi-Fi and connect LocalDevVPN or a compatible external VPN, then try again.")
    replace(setup, "SkyPhone couldn’t connect. Try again and tap Allow if asked to add a VPN configuration. If your VPN is required, check with your provider or IT team.",
            "Couldn’t verify the local route. " + retry)
    reconnect = APP + "GlideReconnect.swift"
    replace(reconnect, "The local connection was interrupted. Try again to reconnect SkyPhone.", retry)
    replace(reconnect, "make sure SkyPhone’s VPN is connected.", "check that your external local VPN is connected.")

    info = plistlib.loads(files["Config/Info.plist"].encode())
    if info["BGTaskSchedulerPermittedIdentifiers"] != ["$(PRODUCT_BUNDLE_IDENTIFIER).probe.*"]:
        raise ValueError("Unexpected background identifier")
    if any(s in files["project.yml"] for s in ("GlideTunnel", "SkydiveActivity", "CODE_SIGN_ENTITLEMENTS", "app-extension")):
        raise ValueError("Unexpected extension or signing configuration")
    if "product: CellUseTunnel" not in files["project.yml"]:
        raise ValueError("Missing local routing dependency")

    # Complete all source and output checks before touching the disposable copy.
    for name, source in files.items():
        if source != original[name]:
            (root / name).write_bytes(source.encode("utf-8"))
            print("Updated", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    adapt(parser.parse_args().source.resolve(strict=True))
