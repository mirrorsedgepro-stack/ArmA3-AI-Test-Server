"""Which buildings have rooms and nothing in them? For every building of the city file: its own floor under its own roof that a man reaches from the street
(doors of full objects open), per storey, and the count of small things already standing under its roof. Starts nothing, touches no server.
  audit.py GROUND [OUT.json] [ROW ...]     GROUND = height of the street in the world; prints one line per building, worst first
  audit.py selftest GROUND ROW             that building reads bare when empty and furnished with things under its roof
verdict: bare = at least 10 m2 reached and under 1 thing per 20 m2; closed = roofed floor that the walk does not reach; else furnished."""
import sys, json, math, os
from multiprocessing import Pool
import numpy as np
import furnish as F
from scene import Scene, model, rot, G
MG = 8
def one(k):
    r = dict(F.CITY)[k]; n = F.nm(r); m = model(n); P = m["V"] @ rot(r).T + np.array(r[1:4]); lo, hi = P.min(0), P.max(0)
    z0 = min(GROUND, lo[2]) - 2.3; box = (lo[0] - MG, hi[0] + MG, lo[1] - MG, hi[1] + MG, z0, max(hi[2], GROUND + 2) + 2)
    S = Scene(*box, F.CITY, opendoors=(k,) if r[10] == 1 else ()); own = Scene(*box, [(k, r)]); zi = int(round((GROUND - z0) / G))
    S.fl[:, :, zi] = True; fr = S.free(); seed = np.zeros_like(fr)
    for sl in (np.s_[:3, :], np.s_[-3:, :], np.s_[:, :3], np.s_[:, -3:]): seed[sl][..., zi - 2:zi + 4] = True
    c = S.flood(seed); ro = own.roof(); fo = own.fl & ro      # its own floor under its own roof: the street under an overhang does not count
    lev = lambda q: {round(float(S.ax[2][z] - GROUND), 1): round(float(q[:, :, z].sum() * G * G)) for z in range(zi - 2, S.n[2]) if q[:, :, z].sum() * G * G >= 4}
    got, all_ = lev(c & fo), lev(fr & fo); here = [0, 0]
    for mine, rows in ((0, F.CITY), (1, [(None, x) for x in FURN])):
        for j, x in rows:
            mm = model(F.nm(x).replace(chr(92), "/"))
            if j == k or (mm and mm["rad"] > 4): continue
            i = ((np.array(x[1:4]) - S.lo) / G).round().astype(int)
            if (i >= 0).all() and (i < S.n).all() and i[2] >= zi - 2 and ro[i[0], i[1], max(i[2] - 2, 0):i[2] + 3].any(): here[mine] += 1
    a = sum(got.values()); t = sum(all_.values())
    v = "none" if t < 10 else "closed" if a < 10 else "bare" if sum(here) < a / 20 else "furnished"
    return dict(row=k, name=n.split("/")[-1], kind=r[10], x=round(r[1], 2), y=round(r[2], 2), reached=got, roofed=all_, area=a, things=here[0], ours=here[1], verdict=v)
def roofed(k):
    """m2 of its own floor under its own roof, for one row of a model"""
    r = dict(F.CITY)[k]; m = model(F.nm(r)); P = m["V"] @ rot(r).T + np.array(r[1:4]); lo, hi = P.min(0) - 1, P.max(0) + 2
    own = Scene(lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], [(k, r)]); return float((own.fl & own.roof()).sum() * G * G)
def buildings(pool):
    first = {}; rows = []
    for k, r in F.CITY:
        m = model(F.nm(r))
        if not m or len(m["V"]) < 4 or not m["T"]: continue
        s = m["V"].max(0) - m["V"].min(0)
        if s[1] >= 2.5 and s[0] * s[2] >= 15: first.setdefault(F.nm(r), k); rows.append((k, F.nm(r)))
    ok = {n for n, a in zip(first, pool.map(roofed, first.values(), 1)) if a >= 10}      # a model with no room is asked once, not per row
    return [k for k, n in rows if n in ok]
p = F.BASE + "/furniture.json"; FURN = json.load(open(p))["rows"] if os.path.exists(p) else []
if __name__ == "__main__":
    if sys.argv[1] == "selftest":      # audit.py selftest GROUND ROW: an empty building must read bare, the same one with things under its roof furnished
        GROUND = float(sys.argv[2]); k = int(sys.argv[3]); r = dict(F.CITY)[k]; FURN = []; e = one(k); assert e["verdict"] == "bare", e
        FURN = [["x", r[1], r[2], GROUND + .1] + list(r[4:])] * (e["area"] // 20 + 1); assert one(k)["verdict"] == "furnished", one(k); print("selftest ok"); sys.exit()
    GROUND = float(sys.argv[1]); out = next((a for a in sys.argv[2:] if a.endswith(".json")), None); only = [int(a) for a in sys.argv[2:] if a.isdigit()]
    with Pool(5, initializer=lambda g: globals().__setitem__("GROUND", g), initargs=(GROUND,)) as pool: res = list(pool.imap_unordered(one, only or buildings(pool), 1))
    res.sort(key=lambda e: ("bare", "closed", "furnished", "none").index(e["verdict"]) * 1e6 - e["area"])
    for e in res: print("%-9s %5d m2  %3d things %3d ours  row %-5d %-42s kind %d  %8.1f %9.1f  %s" % (e["verdict"], e["area"], e["things"], e["ours"], e["row"], e["name"], e["kind"], e["x"], e["y"], e["reached"]))
    if out: json.dump(res, open(out, "w"), indent=0)
