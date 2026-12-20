#!/usr/bin/env python3
"""models.py GAME_FOLDER [OUT]: fills OUT (default: models/ beside tools/) with what the tools read: every *.p3d and config.bin of the game's
structures_f* and props_f* archives (GAME_FOLDER/addons and GAME_FOLDER/*/addons) as x/<archive>/..., and each config.bin as text in cfg/.
About 1.5 GB. The files are the game's own: keep them on your machine, do not publish them."""
import sys, os, glob, fnmatch
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import pbo

def fill(game, out, want=("structures_f*", "props_f*")):
    n = 0
    for p in sorted(glob.glob(game + "/addons/*.pbo") + glob.glob(game + "/*/addons/*.pbo")):
        name = os.path.basename(p)[:-4].lower()
        if not any(fnmatch.fnmatch(name, w) for w in want): continue
        with open(p, "rb") as f:
            for e in pbo.read_header(f)[1]:
                q = e[0].lower().replace("\\", "/")
                if not (q.endswith(".p3d") or q.endswith("config.bin")): continue
                dst = "%s/x/%s/%s" % (out, name, q); os.makedirs(os.path.dirname(dst), exist_ok=True); data = pbo.read_entry(f, e); n += 1
                with open(dst, "wb") as g: g.write(data)
                if q.endswith("config.bin"):
                    os.makedirs(out + "/cfg", exist_ok=True)
                    with open("%s/cfg/%s_%s.cpp" % (out, name, q.replace("/", "_")), "w") as g: g.write(pbo.derap(data))
        print(name, flush=True)
    return n

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    print(fill(sys.argv[1].rstrip("/"), sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "models")), "files")
