#!/usr/bin/env python3
"""Boot the native demo on a read-only virtual disk. Requires QEMU/OVMF."""
from pathlib import Path
import argparse, json, os, select, subprocess, tempfile, time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qemu", default="qemu-system-x86_64")
parser.add_argument("--code", required=True)
parser.add_argument("--vars", required=True)
parser.add_argument("--image", default="build/voramnia.img")
parser.add_argument("--evidence", default="build/omnivault-evidence")
args = parser.parse_args()
directory = Path(args.evidence).resolve()
directory.mkdir(parents=True, exist_ok=True)
log = directory / "serial.log"
err = directory / "qemu.log"
if log.exists(): log.unlink()

with tempfile.TemporaryDirectory(prefix="ov-qmp-") as tmp:
    nvram = Path(tmp) / "vars.fd"
    nvram.write_bytes(Path(args.vars).read_bytes())
    with err.open("wb") as errors:
        process = subprocess.Popen([
            args.qemu, "-machine", "q35,accel=tcg", "-m", "512", "-nic", "none",
            "-display", "none", "-no-reboot", "-serial", f"file:{log}",
            "-qmp", "stdio",
            "-drive", f"if=pflash,unit=0,format=raw,readonly=on,file={Path(args.code).resolve()}",
            "-drive", f"if=pflash,unit=1,format=raw,file={nvram}",
            "-drive", f"if=virtio,format=raw,readonly=on,file={Path(args.image).resolve()}",
        ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, bufsize=0)
        try:
            buffered=bytearray()
            def message():
                deadline=time.monotonic()+10
                while b"\n" not in buffered:
                    if not select.select([process.stdout],[],[],max(0,deadline-time.monotonic()))[0]:
                        raise RuntimeError("QMP response timed out")
                    block=os.read(process.stdout.fileno(),65536)
                    if not block:
                        raise RuntimeError("QEMU exited: "+err.read_text(errors="replace"))
                    buffered.extend(block)
                at=buffered.index(b"\n")
                row=json.loads(bytes(buffered[:at]))
                del buffered[:at+1]
                return row

            assert "QMP" in message()
            def request(name, arguments=None):
                msg={"execute":name}
                if arguments is not None: msg["arguments"]=arguments
                process.stdin.write(json.dumps(msg).encode()+b"\n")
                while True:
                    row=message()
                    if "error" in row: raise RuntimeError(row["error"])
                    if "return" in row: return row["return"]

            def key(name):
                request("send-key", {"keys":[{"type":"qcode","data":name}],"hold-time":40})
                time.sleep(.13)

            def seen(marker, count=1, timeout=30):
                end=time.monotonic()+timeout
                while time.monotonic()<end:
                    data=log.read_text(errors="replace") if log.exists() else ""
                    if data.count(marker)>=count: return
                    if process.poll() is not None or "FATAL EXCEPTION" in data:
                        raise RuntimeError(data[-3000:])
                    time.sleep(.05)
                raise RuntimeError(f"Timed out on {marker!r}; tail: {data[-1600:]}")

            def frame(name):
                dest=directory / (name+".ppm")
                request("screendump", {"filename":str(dest)})
                return dest.read_bytes()

            request("qmp_capabilities")
            seen("VORAMNIA: DESKTOP READY")
            before=frame("01-desktop")
            key("f10")
            seen("OMNIVAULT: LOCKED DEMO")
            locked=frame("02-locked")
            assert locked!=before
            for k in ("n","o","ret"): key(k)
            seen("OMNIVAULT: DEMO UNLOCK REFUSED")
            assert frame("03-refused")!=locked
            for k in ("d","e","m","o","ret"): key(k)
            seen("OMNIVAULT: AUTHENTICATED PUBLIC FIXTURE")
            opened=frame("04-open")
            assert opened!=locked
            key("ret")
            seen("OMNIVAULT: DEMO REVEALED")
            assert frame("05-revealed")!=opened
            key("ret")
            seen("OMNIVAULT: DEMO MASKED")
            assert frame("06-remasked")==opened
            key("ret")
            seen("OMNIVAULT: DEMO REVEALED",2)
            key("down")
            assert frame("07-next")!=opened
            for k in "aether": key(k)
            filtered=frame("08-search")
            assert filtered!=opened
            key("ret")
            seen("OMNIVAULT: DEMO REVEALED",3)
            assert frame("09-search-revealed")!=filtered
            key("f10")
            seen("OMNIVAULT: LOCKED DEMO",2)
            assert frame("10-locked-again")==locked
            key("esc")
            seen("OMNIVAULT: CLOSED AND CLEARED")
            assert frame("11-desktop-again")==before
            for value in ("DEMO-ONLY-72","SIMULATION-44","SYNTHETIC-93","PLACEHOLDER-61"):
                assert value not in log.read_text(errors="replace")
            print("PASS: native desktop → bad unlock → authenticated demo → reveal/hide → search → lock → desktop")
        finally:
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired: process.kill(); process.wait()
