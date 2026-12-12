#!/usr/bin/env python3
"""Exercise native saved data and a real QEMU process cut at a write boundary."""
import argparse, hashlib, json, os, select, signal, struct, subprocess, tempfile, time
from contextlib import contextmanager
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from omnivault_disk import create

p=argparse.ArgumentParser(description=__doc__)
for field in ("code","vars","image","cut-image","evidence"):
    p.add_argument("--"+field,required=True)
p.add_argument("--qemu",default="qemu-system-x86_64")
args=p.parse_args()
evidence=Path(args.evidence).resolve()
evidence.mkdir(parents=True,exist_ok=True)
marker_count={}

@contextmanager
def boot(image,disk,name,cut=False):
    with tempfile.TemporaryDirectory(prefix="ov-vm-") as directory:
        nvram=Path(directory)/"vars.fd"
        nvram.write_bytes(Path(args.vars).read_bytes())
        serial=evidence/(name+".log")
        errors=evidence/(name+".errors")
        cmd=[args.qemu,"-machine","q35,accel=tcg","-cpu","max","-m","512","-nic","none",
             "-display","none","-no-reboot","-qmp","stdio","-serial",f"file:{serial}",
             "-drive",f"if=pflash,unit=0,format=raw,readonly=on,file={Path(args.code).resolve()}",
             "-drive",f"if=pflash,unit=1,format=raw,file={nvram}",
             "-drive",f"if=none,id=boot,format=raw,snapshot=on,file={Path(image).resolve()}",
             "-device","ide-hd,drive=boot,bus=ide.0,bootindex=0",
             "-drive",f"if=none,id=state,format=raw,cache=directsync,file={disk}",
             "-device","virtio-blk-pci,drive=state,disable-modern=on,vectors=0,queue-size=256"]
        with errors.open("wb") as err:
            vm=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,bufsize=0)
            buffered=bytearray()
            def message():
                deadline=time.monotonic()+8
                while b"\n" not in buffered:
                    if not select.select([vm.stdout],[],[],max(0,deadline-time.monotonic()))[0]:
                        raise RuntimeError("QMP response timed out")
                    data=os.read(vm.stdout.fileno(),65536)
                    if not data: raise RuntimeError(errors.read_text(errors="replace"))
                    buffered.extend(data)
                at=buffered.index(b"\n")
                row=json.loads(bytes(buffered[:at]))
                del buffered[:at+1]
                return row
            def request(execute,arguments=None):
                vm.stdin.write(json.dumps({"execute":execute,"arguments":arguments or {}}).encode()+b"\n")
                while True:
                    row=message()
                    if "error" in row: raise RuntimeError(row["error"])
                    if "return" in row: return row["return"]
            def command(key):
                request("send-key",{"keys":[{"type":"qcode","data":key}],"hold-time":40})
                time.sleep(.13)
            def wait(marker,timeout=35):
                deadline=time.monotonic()+timeout
                while time.monotonic()<deadline:
                    data=serial.read_text(errors="replace") if serial.exists() else ""
                    if marker in data: return
                    if vm.poll() is not None or "FATAL EXCEPTION" in data: break
                    time.sleep(.05)
                raise RuntimeError(f"Missing {marker!r}: {data[-2500:]}\n{errors.read_text(errors='replace')}")
            try:
                assert "QMP" in message()
                request("qmp_capabilities")
                wait("VORAMNIA: DESKTOP READY")
                for k in ("f10","d","e","m","o","ret"): command(k)
                wait("OMNIVAULT: AUTHENTICATED PUBLIC FIXTURE")
                yield command,wait,request
            finally:
                if vm.poll() is None:
                    if cut: vm.send_signal(signal.SIGKILL)
                    else: vm.terminate()
                    try: vm.wait(timeout=5)
                    except subprocess.TimeoutExpired: vm.kill(); vm.wait()

def generation(raw,slot):
    p=raw[(8+2*slot)*512:(10+2*slot)*512]
    assert p[:8]==b"OVSAVE02" and not any(p[540:])
    gen=struct.unpack_from("<Q",p,8)[0]
    key=hashlib.pbkdf2_hmac("sha256",b"DEMO",p[16:32],600_000)
    plain=AESGCM(key).decrypt(p[32:44],p[60:540]+p[44:60],p[:44])
    assert len(plain)==480 and b"AETHER LAB" in plain and b"FOUNDRY CONSOLE" in plain
    assert b"AETHER LAB" not in raw and b"FOUNDRY CONSOLE" not in raw
    assert len(plain[64:96].rstrip(b"\0"))==29 and plain[64:69]==b"DEMO-"
    return gen,plain

with tempfile.TemporaryDirectory(prefix="ov-disks-") as tmp:
    disk=Path(tmp)/"dedicated.img"
    foreign=Path(tmp)/"foreign.img"
    create(disk)
    blank=disk.read_bytes()
    foreign.write_bytes(bytes(len(blank)))
    with boot(args.image,foreign,"01-foreign") as (key,wait,qmp):
        wait("OMNIVAULT: DEDICATED VM DISK ABSENT")
        key("f6");key("f2")
    assert not any(foreign.read_bytes())

    with boot(args.image,disk,"02-saved") as (key,wait,qmp):
        wait("OMNIVAULT: DEDICATED VM DISK READY")
        key("f6");wait("OMNIVAULT: SYNTHETIC CHANGE STAGED")
        key("f2");wait("OMNIVAULT: SAVED GENERATION 0x0000000000000001")
        qmp("screendump",{"filename":str(evidence/"saved.ppm")})
    one=disk.read_bytes()
    assert one[:4096]==blank[:4096] and one[5120:]==blank[5120:]
    gen, prior=generation(one,0)
    assert gen==1

    with boot(args.cut_image,disk,"03-cut",cut=True) as (key,wait,qmp):
        wait("OMNIVAULT: RESTORED GENERATION 0x0000000000000001")
        key("f6");key("f2");wait("OMNIVAULT: CUT AFTER INACTIVE TAIL FLUSH")
    torn=disk.read_bytes()
    assert torn[:5632]==one[:5632] and torn[6144:]==one[6144:] and torn[5632:6144]!=one[5632:6144]
    with boot(args.image,disk,"04-recovered") as (key,wait,qmp):
        wait("OMNIVAULT: RECOVERY GENERATION 0x0000000000000001")
        key("f6");key("f2")
        qmp("screendump",{"filename":str(evidence/"recovered.ppm")})
    assert disk.read_bytes()==torn
    assert generation(torn,0)==(1,prior)

    nextdisk=Path(tmp)/"next.img"
    nextdisk.write_bytes(one)
    with boot(args.image,nextdisk,"05-commit-two") as (key,wait,qmp):
        wait("OMNIVAULT: RESTORED GENERATION 0x0000000000000001")
        key("f6");key("f2");wait("OMNIVAULT: SAVED GENERATION 0x0000000000000002")
    two=nextdisk.read_bytes()
    assert generation(two,0)==(1,prior)
    gen, latest=generation(two,1)
    assert gen==2 and latest!=prior
    with boot(args.image,nextdisk,"06-reopened") as (key,wait,qmp):
        wait("OMNIVAULT: RESTORED GENERATION 0x0000000000000002")
    assert nextdisk.read_bytes()==two
    print("PASS: refused foreign disk, committed twice, independently decrypted both saves, cut QEMU during save, recovered original read-only, and reopened latest clean save")
