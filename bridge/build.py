#!/usr/bin/env python3
"""Pack the bridge into a3gm.pbo (the server addon @a3gm).

  python3 bridge/build.py OUT.pbo            pack config.cpp and functions/ into OUT.pbo
  python3 bridge/build.py --generic OUT.pbo  the same with config_generic.cpp as its config: loads without Antistasi
  python3 bridge/build.py --so OUT_DIR       also compile a3gm.c into OUT_DIR/a3gm_x64.so (x86_64 Linux,
                                             in a Debian trixie amd64 container: needs Docker and QEMU binfmt)

Install: OUT.pbo goes to the server's servermods/@a3gm/addons/, a3gm_x64.so to servermods/@a3gm/.
The server reads them at its next start.
"""

import hashlib
import os
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PREFIX = "a3gm"
FILES = ["config.cpp"] + sorted("functions/" + f for f in os.listdir(os.path.join(HERE, "functions")) if f.endswith(".sqf"))


def pack_pbo(path, prefix, files, config="config.cpp"):
    def entry(name, size, method=0, timestamp=0):
        return name.encode() + b"\0" + struct.pack("<5I", method, 0, 0, timestamp, size)

    now = int(time.time())
    header = entry("", 0, method=0x56657273)  # "Vers" header entry
    header += b"prefix\0" + prefix.encode() + b"\0\0"
    blobs = []
    for rel in files:
        with open(os.path.join(HERE, config if rel == "config.cpp" else rel), "rb") as f:
            data = f.read().replace(b"\r\n", b"\n")
        header += entry(rel.replace("/", "\\"), len(data), timestamp=now)
        blobs.append(data)
    header += entry("", 0)  # end of file table
    body = header + b"".join(blobs)
    body += b"\0" + hashlib.sha1(body).digest()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Write beside it and rename: the running server keeps the old file open until its next start
    with open(path + ".tmp", "wb") as f:
        f.write(body)
    os.replace(path + ".tmp", path)


def compile_so(out_dir):
    script = ("apt-get update -qq >/dev/null && apt-get install -y -qq gcc libc6-dev >/dev/null && "
              "gcc -O2 -Wall -Wextra -shared -fPIC -fvisibility=hidden -o /out/a3gm_x64.so a3gm.c && "
              f"chown {os.getuid()}:{os.getgid()} /out/a3gm_x64.so")
    subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "-v", f"{HERE}:/src:ro", "-v", f"{os.path.abspath(out_dir)}:/out",
                    "-w", "/src", "debian:trixie-slim", "sh", "-c", script], check=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--so":
        compile_so(sys.argv[2])
    elif len(sys.argv) in (2, 3) and not sys.argv[-1].startswith("-") and sys.argv[1:-1] in ([], ["--generic"]):
        pack_pbo(sys.argv[-1], PREFIX, FILES, "config_generic.cpp" if len(sys.argv) == 3 else "config.cpp")
        print("%s: %d files" % (sys.argv[-1], len(FILES)))
    else:
        sys.exit(__doc__)
