#!/usr/bin/env python3
"""Read and write Arma PBO archives, and decode binarized configs (config.bin).

  pbo.py list    <file.pbo>
  pbo.py extract <file.pbo> <glob> <outdir>     (glob matches the lowercased path, / separators)
  pbo.py derap   <config.bin>                   (prints config.cpp text)
  pbo.py pack    <srcdir> <out.pbo> <prefix>    (no compression, no binarizing)
  pbo.py selftest
"""
import fnmatch, hashlib, os, struct, sys


def _asciiz(f):
    out = bytearray()
    while (c := f.read(1)) not in (b"\0", b""):
        out += c
    return out.decode("latin-1")


def read_header(f):
    """-> (properties, [(name, method, origsize, datasize, offset)])"""
    props, entries = {}, []
    while True:
        name = _asciiz(f)
        method, orig, _res, _ts, size = struct.unpack("<5I", f.read(20))
        if not name and method == 0x56657273:  # 'Vers': property list follows
            while k := _asciiz(f):
                props[k] = _asciiz(f)
            continue
        if not name:
            break
        entries.append([name.replace("\\", "/"), method, orig, size])
    pos = f.tell()
    for e in entries:
        e.append(pos)
        pos += e[3]
    return props, entries


def _unlzss(data, outlen):
    # shortcut: BI LZSS without checksum verification; only old PBOs compress entries
    out, i, n = bytearray(), 0, len(data)
    while len(out) < outlen and i < n:
        flags = data[i]; i += 1
        for bit in range(8):
            if len(out) >= outlen or i >= n:
                break
            if flags >> bit & 1:
                out.append(data[i]); i += 1
            else:
                b1, b2 = data[i], data[i + 1]; i += 2
                rpos = len(out) - (b1 | (b2 & 0xF0) << 4)
                for k in range((b2 & 0x0F) + 3):
                    p = rpos + k
                    out.append(out[p] if p >= 0 else 0x20)
    return bytes(out[:outlen])


def read_entry(f, e):
    f.seek(e[4])
    data = f.read(e[3])
    return _unlzss(data, e[2]) if e[1] == 0x43707273 and e[2] != e[3] else data


def pack(srcdir, out, prefix):
    files = sorted(
        os.path.relpath(os.path.join(d, n), srcdir)
        for d, _, ns in os.walk(srcdir) for n in ns if n != "$PBOPREFIX$"
    )
    h = hashlib.sha1()
    with open(out, "wb") as f:
        def w(b):
            h.update(b); f.write(b)
        w(b"\0" + struct.pack("<5I", 0x56657273, 0, 0, 0, 0))
        w(b"prefix\0" + prefix.encode() + b"\0\0")
        blobs = []
        for rel in files:
            data = open(os.path.join(srcdir, rel), "rb").read()
            blobs.append(data)
            w(rel.replace("/", "\\").encode() + b"\0" + struct.pack("<5I", 0, len(data), 0, 0, len(data)))
        w(b"\0" * 21)
        for b in blobs:
            w(b)
        f.write(b"\0" + h.digest())
    return files


# ---- rapified config -> text -------------------------------------------------
class _R:
    def __init__(self, b):
        self.b, self.p = b, 0

    def u8(self):
        self.p += 1; return self.b[self.p - 1]

    def u32(self):
        self.p += 4; return struct.unpack_from("<I", self.b, self.p - 4)[0]

    def i32(self):
        self.p += 4; return struct.unpack_from("<i", self.b, self.p - 4)[0]

    def f32(self):
        self.p += 4; return struct.unpack_from("<f", self.b, self.p - 4)[0]

    def s(self):
        e = self.b.index(b"\0", self.p)
        v = self.b[self.p:e].decode("utf-8", "replace"); self.p = e + 1; return v

    def cint(self):
        v = shift = 0
        while True:
            c = self.u8(); v |= (c & 0x7F) << shift; shift += 7
            if c < 0x80:
                return v


def _q(s):
    return '"' + s.replace('"', '""') + '"'


def _val(r, t):
    if t == 0: return _q(r.s())
    if t == 1: return repr(round(r.f32(), 6))
    if t == 2: return str(r.i32())
    if t == 3: return "{" + ",".join(_val(r, r.u8()) for _ in range(r.cint())) + "}"
    if t == 4: return _q(r.s())  # variable reference
    if t == 6: r.p += 8; return str(struct.unpack_from("<q", r.b, r.p - 8)[0])
    raise ValueError(f"value type {t} at {r.p}")


def _body(r, off, ind, out):
    r.p = off
    parent = r.s()
    for _ in range(r.cint()):
        t = r.u8()
        if t == 0:
            name, sub = r.s(), r.u32()
            keep = r.p
            r.p = sub; par = r.s(); r.p = keep
            out.append(f"{ind}class {name}{': ' + par if par else ''} {{")
            _body(r, sub, ind + "\t", out)
            r.p = keep
            out.append(f"{ind}}};")
        elif t == 1:
            st = r.u8(); name = r.s()
            out.append(f"{ind}{name} = {_val(r, st)};")
        elif t == 2:
            name = r.s(); out.append(f"{ind}{name}[] = {_val(r, 3)};")
        elif t == 3:
            out.append(f"{ind}class {r.s()};")
        elif t == 4:
            out.append(f"{ind}delete {r.s()};")
        elif t == 5:
            r.u32(); name = r.s(); out.append(f"{ind}{name}[] += {_val(r, 3)};")
        else:
            raise ValueError(f"entry type {t} at {r.p}")
    return parent


def derap(data):
    if data[:4] != b"\0raP":
        return data.decode("utf-8", "replace")  # already text
    out = []
    _body(_R(data), 16, "", out)
    return "\n".join(out) + "\n"


def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(f"{t}/src/sub")
        open(f"{t}/src/config.cpp", "w").write("class CfgPatches {};")
        open(f"{t}/src/sub/a.sqf", "w").write("hint 'x';")
        pack(f"{t}/src", f"{t}/o.pbo", "chr\\test")
        with open(f"{t}/o.pbo", "rb") as f:
            props, es = read_header(f)
            assert props == {"prefix": "chr\\test"}, props
            assert [e[0] for e in es] == ["config.cpp", "sub/a.sqf"], es
            assert read_entry(f, es[1]) == b"hint 'x';"
    # raP: class A: B { x = 5; s = "q"; arr[] = {1, "z"}; };
    body_a = b"B\0" + b"\x03" + b"\x01\x02x\0" + struct.pack("<i", 5) + b"\x01\x00s\0q\0" + b"\x02arr\0\x02\x02" + struct.pack("<i", 1) + b"\x00z\0"
    root = b"\0" + b"\x01" + b"\x00A\0"
    raw = b"\0raP" + struct.pack("<3I", 0, 8, 0) + root + struct.pack("<I", 16 + len(root) + 4) + body_a
    txt = derap(raw)
    assert 'class A: B {' in txt and "x = 5;" in txt and 'arr[] = {1,"z"};' in txt, txt
    print("selftest ok")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["selftest"]:
        selftest()
    elif a[:1] == ["list"]:
        with open(a[1], "rb") as f:
            props, es = read_header(f)
        print(props)
        for e in es:
            print(e[3], e[0])
    elif a[:1] == ["extract"]:
        with open(a[1], "rb") as f:
            props, es = read_header(f)
            for e in es:
                if fnmatch.fnmatch(e[0].lower(), a[2]):
                    dst = os.path.join(a[3], e[0].lower())
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    open(dst, "wb").write(read_entry(f, e))
                    print(dst)
    elif a[:1] == ["derap"]:
        sys.stdout.write(derap(open(a[1], "rb").read()))
    elif a[:1] == ["pack"]:
        print(len(pack(a[1], a[2], a[3])), "files ->", a[2])
    else:
        sys.exit(__doc__)
