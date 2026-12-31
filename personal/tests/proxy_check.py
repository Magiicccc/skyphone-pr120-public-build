"""Check native HTTP CONNECT and SOCKS5 clients against non-forwarding loopback peers."""
import base64
from pathlib import Path
import platform
import socketserver
import subprocess
import tempfile
import threading

HERE = Path(__file__).resolve().parent
SRC = Path("Examples/CellUseDemo")


class Peer(socketserver.StreamRequestHandler):
    timeout = 5

    def http(self):
        if not self.rfile.readline(1024).startswith(b"CONNECT chatgpt.com:443 HTTP/"):
            return
        headers = {}
        while True:
            line = self.rfile.readline(4096)
            if line in (b"", b"\r\n"):
                break
            key, _, value = line.partition(b":")
            headers[key.lower()] = value.strip()
        auth = headers.get(b"proxy-authorization")
        if self.server.auth and not auth:
            self.wfile.write(b'HTTP/1.1 407 Proxy Authentication Required\r\n'
                             b'Proxy-Authenticate: Basic realm="test"\r\n'
                             b'Connection: close\r\nContent-Length: 0\r\n\r\n')
            return
        expected = b"Basic " + base64.b64encode(b"unit:test") if self.server.auth else None
        if auth != expected:
            return
        self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        self.observe_tls()

    def field(self):
        return self.rfile.read(self.rfile.read(1)[0])

    def socks(self):
        method = 2 if self.server.auth else 0
        if self.rfile.read(1) != b"\x05" or method not in self.field():
            return
        self.wfile.write(bytes([5, method]))
        if self.server.auth:
            if self.rfile.read(1) != b"\x01" or self.field() != b"unit" or self.field() != b"test":
                return
            self.wfile.write(b"\x01\x00")
        if self.rfile.read(4) != b"\x05\x01\x00\x03" or self.field() != b"chatgpt.com":
            return
        if self.rfile.read(2) != b"\x01\xbb":
            return
        self.wfile.write(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x00")
        self.observe_tls()

    def observe_tls(self):
        # Only inspect the record type. Never terminate TLS or contact a remote server.
        if self.rfile.read(2) == b"\x16\x03":
            self.server.ok.set()

    def handle(self):
        if self.server.kind == "HTTP":
            self.http()
        else:
            self.socks()


def check(binary, kind, auth):
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Peer) as peer:
        peer.kind, peer.auth, peer.ok = kind, auth, threading.Event()
        thread = threading.Thread(target=peer.serve_forever, daemon=True)
        thread.start()
        mode = "auth" if auth else "anonymous"
        try:
            subprocess.run([binary, kind, str(peer.server_address[1]), mode], timeout=20, check=True)
            assert peer.ok.is_set(), f"{kind} {mode} did not carry the TLS handshake"
            print(kind, mode, "CONNECT and TLS observed", flush=True)
        finally:
            peer.shutdown()
            thread.join()


def run():
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "wire.o"
        binary = Path(tmp) / "check"
        subprocess.run(["cc", "-std=c11", "-c", SRC / "TrojanWire.c", "-o", obj], check=True)
        for main in [Path("Tests/Trojan/ProxySmoke.swift"), HERE / "ProxyCheck.swift"]:
            subprocess.run(["swiftc", "-swift-version", "6", "-parse-as-library",
                            "-target", platform.machine() + "-apple-macosx15.0",
                            "-import-objc-header", SRC / "TrojanWire.h", SRC / "TrojanRoute.swift",
                            SRC / "TrojanRelay.swift", main, obj, "-o", binary], check=True)
            if main.name == "ProxySmoke.swift":
                subprocess.run([binary], timeout=25, check=True)
            else:
                for kind in ("HTTP", "SOCKS5"):
                    for auth in (False, True):
                        check(binary, kind, auth)


if __name__ == "__main__":
    run()
