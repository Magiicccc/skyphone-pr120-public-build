"""Run against the disposable, patched app tree, without a phone or live clipboard."""
from pathlib import Path
import os
import subprocess
import tempfile

def extract(path, start, stop):
    source = Path(path).read_text(encoding="utf8")
    return source[source.index(start):source.index(stop, source.index(start))]

def main():
    stage = extract("Patches/foreground.rs", "async fn stage_text(", "// A single universal HID report")
    board = extract("Patches/clipboard.rs", "impl PasteboardSnapshot", "    pub async fn restore_items(") + "}\n"
    ui = extract("Examples/CellUseDemo/GlideLive.swift", "try await PairedLauncher.withStagedText",
                 "inputs += 1; lastAction = Date()")
    assert ui.count(".keyTap(") == 1
    assert ui.index("guard contextIsValid()") < ui.index(".keyTap(")
    assert "KeyRelease.send" in ui
    assert stage.count("board.set_text(") == 1
    assert stage.index("head.change_count") < stage.index("board.set_text")
    assert stage.index("current.owns_paste") < stage.index("quick_launch::finish(id, 1)")
    stub = Path(__file__).with_name("text_input_stub.rs").read_text(encoding="utf8")
    code = stub.replace("// SNIPPET_BOARD", board).replace("// SNIPPET_STAGE", stage)
    with tempfile.TemporaryDirectory(prefix="clipboard-check-") as tmp:
        src = Path(tmp) / "check.rs"
        src.write_bytes(code.encode("utf8"))
        exe = Path(tmp) / ("test.exe" if os.name == "nt" else "test")
        subprocess.run(["rustc", "--edition=2024", "--test", str(src), "-o", str(exe)], check=True)
        subprocess.run([str(exe), "--test-threads=1"], check=True)

if __name__ == "__main__":
    main()
