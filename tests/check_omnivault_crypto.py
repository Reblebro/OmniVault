#!/usr/bin/env python3
"""Compare original freestanding code with an independent host crypto tool."""
import ctypes, hashlib, random, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

lib=ctypes.CDLL(sys.argv[1])
lib.ov_gcm_open.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_char_p,
                          ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p,
                          ctypes.c_size_t,ctypes.c_char_p]
lib.ov_gcm_open.restype=ctypes.c_int
lib.ov_gcm_seal.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_char_p,ctypes.c_char_p,
                          ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p,ctypes.c_size_t]
lib.ov_gcm_seal.restype=ctypes.c_int
lib.ov_demo_key.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p]
lib.ov_demo_key.restype=None
N=0
rng=random.Random(12309)
for alen in (0,1,15,16,17,36,63,1024):
    for clen in (0,1,15,16,17,32,480,1024):
        k,n,a,p=(rng.randbytes(s) for s in (32,12,alen,clen))
        enc=AESGCM(k).encrypt(n,p,a)
        result, tag=ctypes.create_string_buffer(clen),ctypes.create_string_buffer(16)
        assert lib.ov_gcm_seal(result,tag,k,n,a,len(a),p,len(p))
        assert result.raw+tag.raw==enc
        output=ctypes.create_string_buffer(b"sentinel"*128)
        assert lib.ov_gcm_open(output,k,n,a,len(a),enc[:-16],len(p),enc[-16:])==1
        assert output.raw[:clen]==p
        before=output.raw
        wrong=bytes([enc[-16]^1])+enc[-15:]
        assert not lib.ov_gcm_open(output,k,n,a,len(a),enc[:-16],len(p),wrong)
        assert before==output.raw
        N+=1
for password in (b"DEMO",b"other synthetic passphrase",b"x"*40):
    salt=rng.randbytes(16)
    out=ctypes.create_string_buffer(32)
    lib.ov_demo_key(out,password,len(password),salt)
    assert out.raw==hashlib.pbkdf2_hmac("sha256",password,salt,600_000)
print(f"PASS: {N} independent AES-GCM cross-checks with tag failures, 3 independent PBKDF2 cross-checks")
