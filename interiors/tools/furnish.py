"""Furnishes a storey of a building from the game's own model files, and checks the result. Starts nothing, touches no server.
  furnish.py check NAME [...]           settle, then find overlaps, pieces in a drawn wall, floating things, blocked doors, pieces on the
                                        walking lines of AI or on a place for men, lost floor; for every building the file names
  furnish.py draw NAME OUTDIR [ONLY]    pictures from every view in the file + a plan (roof cut off)
  furnish.py plan HOSTX HOSTY FLOOR OUT.png     bare plan of a storey with a 1 m grid, to design on
  furnish.py emit                       checks every places/*.json and writes furniture.json: {"rows": pieces in world coordinates, as load.py
                                        describes rows but with the name itself in front, "hung": numbers of the rows that hang on a wall,
                                        "dip": [row, metres] where the drawn surface a piece stands on is that far from the solid one}.
                                        test/bed.py scenario furniture tries that file in the game; your own loader builds it for players
  furnish.py size CLASS [...]           width x height x depth, and which class names exist
  furnish.py selftest [NAME]            the tool tests itself; with a place also: that place passes, and fails with a piece pushed into a wall
places/NAME.json, everything in the host building's own frame: x right, z front, metres; h = degrees, 0 looks to +z, 90 to +x
 {"title":..., "hosts":[[worldx,worldy],...], "floor": model y of the floor, "box":[x0,z0,x1,z1] the area looked at,
  "seed":[x,z] a spot a man walks in from, "keep":[[x,z],...] spots he must still reach,
  "items":[{"c":class,"x":,"z":,"h":, "y": search height over the floor (default 0; a thing on a table: the table's height),
            "wall":true (hangs; y = height of its lowest point), "k":0 simple / 1 full object (lamps) / 2 full, frozen,
            "dz": last correction in metres (at most 0.08), where the solid surface is not the drawn one (soil in a planter, a desk top),
            "sunk": true = its solid part may reach into the building's solid part, because the wall is drawn behind its solid shape}],
  "views":[[ex,ez,eyeheight, ax,az,height looked at, fov],...]}
An item drops onto the highest solid surface at or under floor+y+0.15, then moves to the DRAWN surface there if one lies within 12 cm (not with "dz");
list a table before what stands on it."""
import sys, os, re, json, math, glob
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from load import BASE
if os.path.isdir(BASE + "/models"): os.chdir(BASE + "/models")      # x/<pbo>/...p3d and cfg/*.cpp, see the README
import numpy as np
from scipy import ndimage
import scene
from scene import model, path, rot, rowsall
from odol import load
NAMES = scene.d[3]; VIS = {}; FIX = {}
DONE = {tuple(r[1:4]) for r in (json.load(open(BASE + "/furniture.json"))["rows"] if os.path.exists(BASE + "/furniture.json") else [])}
CITY = [(k, r) for k, r in rowsall() if tuple(r[1:4]) not in DONE]      # the bare city: furniture already built in is left out
nm = lambda r: NAMES[r[0]] if isinstance(r[0], int) else r[0]

def vis(n):
    if n not in VIS:
        L = load(path(n), ("visual",))["lods"]["visual"]; VIS[n] = (np.array(L["v"]), L["faces"])
    return VIS[n]

def extent(n):
    V = vis(n)[0]; g = model(n)["V"]; V = np.concatenate([V, g]) if len(g) > 1 else V
    return V.min(0), V.max(0)

def fixtures(r):
    """what the game draws in a building besides its own shape (its proxies: radiators, basins, lamps, stacks of bricks ...), as rows of their own.
    Scatter on the floor (low, with no solid part) and what has no model file here are left out"""
    n = nm(r)
    if n not in FIX:
        FIX[n] = []
        for name, m in (load(path(n), ("visual",))["lods"]["visual"]["proxies"] if path(n) else ()):
            q = name.strip("\\").replace("\\", "/").lower() + ".p3d"
            if path(q) and len(vis(q)[0]) and (np.ptp(vis(q)[0][:, 1]) > .3 or (model(q) and model(q)["C"])): FIX[n].append((q, np.array(m[:9]).reshape(3, 3).T, np.array(m[9:12])))
    M = rot(r); s = r[11] if len(r) > 11 else 1; p = np.array(r[1:4], float)
    return [[q, *(M @ t * s + p), *(M @ A)[:, 2], *(M @ A)[:, 1], 0, s] for q, A, t in FIX[n]]

def hulls(r, doors=None):
    """convex solid parts in the world: [(points, planes)]; doors: True only the doors, False all but them"""
    m = model(nm(r)); M = rot(r); s = r[11] if len(r) > 11 else 1; p = np.array(r[1:4], float); C = [(P, E) for P, E, dr in m["C"] if doors is None or dr == doors] if m else []
    if not C and isinstance(r[0], str) and not doors:                       # furniture with no solid part: its box
        a, b = extent(r[0]); from itertools import product
        P = np.array(list(product(*zip(a, b)))); C = [(P, scene.ConvexHull(P, qhull_options="QJ").equations)]
    out = []
    for P, E in C:
        N = E[:, :3] @ M.T; out.append((P @ M.T * s + p, np.column_stack([N, E[:, 3] * s - N @ p])))
    return out

def inside(hs, Q, eps=0.01):
    hit = np.zeros(len(Q), bool)
    for P, E in hs:
        a, b = P.min(0), P.max(0); k = ((Q >= a) & (Q <= b)).all(1) & ~hit
        if k.any(): hit[k] = (Q[k] @ E[:, :3].T + E[:, 3] <= -eps).all(1)
    return hit

def tops(hs, tris, XY, zmax):
    """highest surface at or under zmax below each point"""
    best = np.full(len(XY), -1e9)
    for P, E in hs:
        a, b = P.min(0), P.max(0); k = ((XY >= a[:2]) & (XY <= b[:2])).all(1)
        if not k.any() or a[2] > zmax: continue
        q = XY[k] @ E[:, :2].T + E[:, 2 + 1]; nz = E[:, 2]; hi = np.full(q.shape, 1e9); lo = np.full(q.shape, -1e9)
        u = nz > 1e-6; d = nz < -1e-6; hi[:, u] = -q[:, u] / nz[u]; lo[:, d] = -q[:, d] / nz[d]; ok = (q[:, ~u & ~d] <= 0).all(1)
        h, l = hi.min(1), lo.max(1); h[~(ok & (h >= l) & (h <= zmax))] = -1e9; best[k] = np.maximum(best[k], h)
    for A, B, C in tris:
        dd = (B[0] - A[0]) * (C[1] - A[1]) - (C[0] - A[0]) * (B[1] - A[1])
        if abs(dd) < 1e-9: continue
        X, Y = XY[:, 0] - A[0], XY[:, 1] - A[1]; u = (X * (C[1] - A[1]) - (C[0] - A[0]) * Y) / dd; v = ((B[0] - A[0]) * Y - X * (B[1] - A[1])) / dd
        z = A[2] + u * (B[2] - A[2]) + v * (C[2] - A[2]); k = (u >= 0) & (v >= 0) & (u + v <= 1) & (z <= zmax); best[k] = np.maximum(best[k], z[k])
    return best

class Place:
    def __init__(s, name, host=0, data=None):
        s.name = name; s.p = data or json.load(open("%s/places/%s.json" % (BASE, name))); hx, hy = s.p["hosts"][host]
        s.k, s.h = min(CITY, key=lambda kr: math.hypot(kr[1][1] - hx, kr[1][2] - hy) + (0 if re.search(s.p.get("like", "."), nm(kr[1]), re.I) else 1e6))
        assert math.hypot(s.h[1] - hx, s.h[2] - hy) < 0.1, "no building at %g,%g" % (hx, hy)
        s.M = rot(s.h); s.o = np.array(s.h[1:4], float); s.fz = s.o[2] + s.p["floor"]; x0, z0, x1, z1 = s.p["box"]
        c = s.w((x0 + x1) / 2, 0, (z0 + z1) / 2); rad = math.hypot(x1 - x0, z1 - z0) / 2 + 2
        s.near = [(k, r) for k, r in CITY if model(nm(r)) and math.dist(r[1:4], c) < model(nm(r))["rad"] * (r[11] if len(r) > 11 else 1) + rad]
        s.near += [(None, q) for k, r in list(s.near) for q in fixtures(r) if s.fz - 1 < q[3] < s.fz + 3.5 and math.dist(q[1:3], c[:2]) < rad + 2]
        s.walls = [h for k, r in s.near for h in hulls(r, False)]; s.doors = [h for k, r in s.near for h in hulls(r, True)]
        a, b = c - [rad, rad, 0], c + [rad, rad, 0]; near = lambda h: h[0][:, 2].max() > s.fz - 1 and h[0][:, 2].min() < s.fz + 4 and (h[0].max(0) > a)[:2].all() and (h[0].min(0) < b)[:2].all()
        s.walls = [h for h in s.walls if near(h)]; s.doors = [h for h in s.doors if near(h)]
        s.tris = [t for k, r in s.near for t in (np.array(q) @ rot(r).T * (r[11] if len(r) > 11 else 1) + np.array(r[1:4]) for q in model(nm(r))["T"]) if s.fz - 1 < t[:, 2].max() and t[:, 2].min() < s.fz + 4]
        s.faults = []; s.rows = []; s.settle()
    def w(s, x, y, z): return s.o + s.M @ np.array([x, y, z], float)
    def head(s, h): f = s.M @ np.array([math.sin(math.radians(h)), 0, math.cos(math.radians(h))]); return f / np.linalg.norm(f)
    def settle(s):
        hs = list(s.walls); tris = list(s.tris)
        lev = []                                         # drawn level faces of the pieces placed so far
        s.zs = {}                                        # item -> the solid surface it would have stood on, where it was moved to the drawn one
        for i, t in enumerate(s.p["items"]):
            c = t["c"]
            if not path(c): s.faults.append("%s: no such class" % c); s.rows.append(None); continue
            if c.endswith(".p3d"):                     # the tools find a model by its file name; the game needs its true path: a3/<archive name, one _ as />/<path in it>
                arch, rel = path(c).split("/", 2)[1:]
                if not (c.lower().endswith("/" + rel) and c[:-len(rel) - 1].lower().replace("/", "_") == "a3_" + arch): s.faults.append("%d %s: the game will not find this path; the file is %s in the archive %s" % (i, c, rel, arch))
            lo, hi = extent(c); f = s.head(t.get("h", 0)); q = s.w(t["x"], 0, t["z"]); row = [c, q[0], q[1], 0.0, f[0], f[1], 0.0, 0, 0, 1, t.get("k", 0), 1]; R = rot(row)
            g = [lo[0] + (hi[0] - lo[0]) * (np.arange(5) + .5) / 5, lo[2] + (hi[2] - lo[2]) * (np.arange(5) + .5) / 5]; F = np.array([[a, 0, b] for a in g[0] for b in g[1]]) @ R.T + [q[0], q[1], 0]
            if t.get("wall"):
                z = s.fz + t["y"]; m = (lo + hi) / 2; back = []
                for ax, sg in ((2, -1), (2, 1), (0, -1), (0, 1)):
                    v = m.copy(); v[ax] = (lo if sg < 0 else hi)[ax] + sg * 0.05; back.append(v @ R.T + [q[0], q[1], z - lo[1]])
                v = m.copy(); v[1] = hi[1] + 0.05; back.append(v @ R.T + [q[0], q[1], z - lo[1]])      # or under a ceiling
                if not inside(s.walls, np.array(back), 0).any(): s.faults.append("%d %s hangs on nothing" % (i, c))
            else:
                T = tops(hs, tris, F[:, :2], s.fz + t.get("y", 0) + 0.15); z = T.max()
                if z < s.fz - 0.5: s.faults.append("%d %s: no floor under it" % (i, c)); z = s.fz
                elif (T > z - 0.06).mean() < 0.6: s.faults.append("%d %s: only %d %% of it is supported" % (i, c, 100 * (T > z - 0.06).mean()))
                if t.get("y", 0) >= 0.3 and z < s.fz + t["y"] - 0.4: s.faults.append("%d %s: meant to stand at %.2f m, fell to %.2f m (is the table under it, and listed before it?)" % (i, c, t["y"], z - s.fz))
                if "dz" not in t and os.environ.get("FURNISH_SOLID") != "1":      # stand on what is DRAWN there: a drawn floor or table top is often 2 to 5 cm off the solid one
                    a, b = F.min(0)[:2] - .05, F.max(0)[:2] + .05; L = np.concatenate([s.level(), *lev]) if lev else s.level()
                    L = L[(L[:, :, 2].max(1) > z - .12) & (L[:, :, 2].min(1) < z + .12) & (L[:, :, :2].max(1) > a).all(1) & (L[:, :, :2].min(1) < b).all(1)]
                    D = tops([], L, F[:, :2], z + .12) if len(L) else np.zeros(0); D = D[D > z - .12]
                    if len(D) >= .6 * len(F): s.zs[i] = z; z = float(np.median(D)) + lo[1] - float(vis(c)[0][:, 1].min())      # and its own drawn underside goes there, not its solid one
            row[3] = z - lo[1] + t.get("dz", 0); s.rows.append(row); h = hulls(row); hs += h; lev.append(s.level(row))
            m = model(c); tris += [np.array(q_) @ R.T + np.array(row[1:4]) for q_ in m["T"]] if m else []
    def drawn(s):
        """upright drawn faces of the buildings around, as triangles: what a player sees as walls (solid shapes differ from them by up to 25 cm)"""
        if not hasattr(s, "vw"):
            x0, z0, x1, z1 = s.p["box"]; c = s.w((x0 + x1) / 2, 0, (z0 + z1) / 2); rad = math.hypot(x1 - x0, z1 - z0) / 2 + 1; out = [np.zeros((0, 3, 3))]
            for k, r in s.near:
                V, Fs = vis(nm(r))
                if not len(V) or not len(Fs): continue      # an object with no drawn shape (an invisible barrier)
                V = V @ rot(r).T * (r[11] if len(r) > 11 else 1) + np.array(r[1:4]); T = V[np.array([(q[0], q[i], q[i + 1]) for q in Fs for i in range(1, len(q) - 1)])]
                T = T[(T[:, :, 2].max(1) > s.fz + .05) & (T[:, :, 2].min(1) < s.fz + 3.5) & (np.abs(T.mean(1) - c)[:, :2].max(1) < rad)]; N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); l = np.linalg.norm(N, axis=1)
                out.append(T[(l > 1e-9) & (np.abs(N[:, 2]) < .7 * l)])
            s.vw = np.concatenate(out); s.vlo, s.vhi = s.vw.min(1), s.vw.max(1)
        return s.vw
    def level(s, row=None):
        """drawn level faces as triangles: of one piece, else of the buildings around near the storey's floor"""
        def of(r):
            V, Fs = vis(nm(r))
            if not len(V) or not len(Fs): return np.zeros((0, 3, 3))      # an object with no drawn shape (an invisible barrier)
            V = V @ rot(r).T * (r[11] if len(r) > 11 else 1) + np.array(r[1:4]); T = V[np.array([(q[0], q[i], q[i + 1]) for q in Fs for i in range(1, len(q) - 1)])]
            N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); l = np.linalg.norm(N, axis=1); return T[(l > 1e-9) & (np.abs(N[:, 2]) > .9 * l)]
        if row is not None: return of(row)
        if not hasattr(s, "vl"):
            x0, z0, x1, z1 = s.p["box"]; c = s.w((x0 + x1) / 2, 0, (z0 + z1) / 2); rad = math.hypot(x1 - x0, z1 - z0) / 2 + 1; out = [np.zeros((0, 3, 3))]
            for k, r in s.near:
                T = of(r); out.append(T[(T[:, :, 2].max(1) > s.fz - .6) & (T[:, :, 2].min(1) < s.fz + .6) & (np.abs(T.mean(1) - c)[:, :2].max(1) < rad + 20)])
            s.vl = np.concatenate(out)
        return s.vl
    def behind(s, row):
        """-> (share of the piece's drawn corners that lie behind a drawn wall, as seen from its middle; how deep in metres)"""
        T = s.drawn(); V = vis(row[0])[0] @ rot(row).T + np.array(row[1:4]); V = V[np.linspace(0, len(V) - 1, min(len(V), 90)).astype(int)]; a, b = V.min(0), V.max(0); c = (a + b) / 2
        T = T[((s.vhi > a - .02) & (s.vlo < b + .02)).all(1)]
        if not len(T): return 0, 0
        D = V - c; e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]; P = np.cross(D[:, None, :], e2[None]); det = (P * e1[None]).sum(2); det = np.where(np.abs(det) < 1e-12, 1e-12, det); S = c - T[:, 0]
        u = (P * S[None]).sum(2) / det; Q = np.cross(S, e1); v = (D[:, None, :] * Q[None]).sum(2) / det; t = (e2 * Q).sum(1)[None] / det; deep = (1 - t) * np.linalg.norm(D, axis=1)[:, None]
        hit = (u >= 0) & (v >= 0) & (u + v <= 1) & (t > .02) & (t < 1) & (deep > .015); n = hit.any(1)
        return n.mean(), float(np.where(hit, deep, 0).max())
    def check(s):
        g = 0.04; H = [hulls(r) if r else [] for r in s.rows]; low = [bool(h) and max(P[:, 2].max() for P, _ in h) < s.fz + 0.06 for h in H]; x0, z0, x1, z1 = s.p["box"]
        for i, r in enumerate(s.rows):
            if not H[i]: continue
            P = np.concatenate([p for p, _ in H[i]]); a, b = P.min(0), P.max(0); st = max(g, (np.prod(b - a) / 2e5) ** (1 / 3)); ax = [np.arange(a[j] + st / 2, b[j], st) for j in range(3)]
            if min(map(len, ax)) == 0: continue
            Q = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3); Q = Q[inside(H[i], Q)]; c = r[0]
            if i in s.zs: Q = Q[Q[:, 2] > s.zs[i] + .02]      # standing on the drawn surface, its foot may dip into the solid one under it: not a cut
            def over(hs, what, lim=0.4):
                v = inside(hs, Q, 0.015).sum() * st ** 3 * 1000
                if v > max(lim, 0.01 * len(Q) * st ** 3 * 1000): s.faults.append("%d %s cuts %.1f l into %s" % (i, c, v, what))
            it = s.p["items"][i]; share, deep = s.behind(r)
            if share >= .05: s.faults.append("%d %s: %d %% of it is behind a drawn wall, up to %d cm" % (i, c, 100 * share, 100 * deep))
            if abs(it.get("dz", 0)) > .08: s.faults.append("%d %s: dz is for a few cm only" % (i, c))
            if not (it.get("dz") or it.get("sunk")): over([h for h in s.walls], "the building")
            over(s.doors, "a door")
            for j in range(i):
                if H[j] and not low[j] and not low[i]: over(H[j], "%d %s" % (j, s.rows[j][0]), 3 if s.p["items"][i].get("dz", 0) < 0 else 0.4)      # sunk on purpose
            if a[2] < s.fz + 1.9 and b[2] > s.fz + 0.1:
                for Pd, _ in s.doors:
                    if Pd[:, 2].min() > s.fz + 1: continue
                    u, v = Pd.min(0), Pd.max(0); gap = math.hypot(*np.maximum(0, np.maximum(u[:2] - b[:2], a[:2] - v[:2])))
                    if gap < 0.7 and not (s.p["items"][i].get("wall") and s.p["items"][i]["y"] > 1.9): s.faults.append("%d %s stands %.1f m from a door" % (i, c, gap)); break
        S = s.lines()
        if S:
            pts = np.concatenate([np.linspace(a, b, max(2, int(np.linalg.norm(b - a) / .05))) for a, b in S])
            for i, r in enumerate(s.rows):
                near = [float((pts @ scene.ConvexHull(((P - s.o) @ s.M)[:, [0, 2]], qhull_options="QJ").equations[:, :2].T + scene.ConvexHull(((P - s.o) @ s.M)[:, [0, 2]], qhull_options="QJ").equations[:, 2]).max(1).min())
                        for P, _ in H[i] if P[:, 2].max() > s.fz + .3 and P[:, 2].min() < s.fz + 2]      # to the nearest side of its ground plan: never more than the true distance
                if near and min(near) < .4: s.faults.append("%d %s: %s a walking line of AI soldiers (keep 0.4 m off)" % (i, r[0], "on" if min(near) <= 0 else "%.2f m from" % min(near)))
        V = [v for n, v in s.spots()]
        for i, r in enumerate(s.rows if V else []):      # a place for a man that the game hands out (garrisons, loot) must stay free
            d = [float((np.array(V) @ e[:, :2].T + e[:, 2]).max(1).min()) for e in (scene.ConvexHull(((P - s.o) @ s.M)[:, [0, 2]], qhull_options="QJ").equations for P, _ in H[i] if P[:, 2].max() > s.fz + .2 and P[:, 2].min() < s.fz + 2)]
            if d and min(d) < .3: s.faults.append("%d %s: stands on a place for men of the building (keep 0.3 m off)" % (i, r[0]))
        s.walk(H, low); return s.faults
    def lines(s):
        """the host's walking lines for AI on this storey, host frame x, z: the edges of its 'paths' shape. AI in a real building walk along them and do not steer
        round furniture that is a simple object. None for a host that is a simple object itself: the game gives it no such lines"""
        L = model(nm(s.h))["L"].get("paths") if s.h[10] else None
        if not L or not L["v"]: return []
        V = np.array(L["v"]); E = {(min(a, b), max(a, b)) for q in L["faces"] for a, b in zip(q, list(q[1:]) + [q[0]])}; f = s.p["floor"]
        return [(V[a][[0, 2]], V[b][[0, 2]]) for a, b in E if abs(V[a][1] - f) < 1.2 or abs(V[b][1] - f) < 1.2]
    def spots(s):
        """the host's places for men on this storey (pos1, pos2 ... of its 'paths' shape), host frame x, z; none for a simple object"""
        L = model(nm(s.h))["L"].get("paths") if s.h[10] else None
        return [(n, np.array(L["v"][vs[0]])[[0, 2]]) for n, (fs, vs) in (L["sel"].items() if L else ()) if re.match(r"pos\d+$", n) and vs and abs(L["v"][vs[0]][1] - s.p["floor"]) < 1.2]
    def walk(s, H, low):
        g = 0.08; x0, z0, x1, z1 = s.p["box"]; X = np.arange(x0, x1, g); Z = np.arange(z0, z1, g); base = np.array([s.w(x, 0, z)[:2] for x in X for z in Z])
        fl = tops(s.walls, s.tris, base, s.fz + 0.3).reshape(len(X), len(Z)) > s.fz - 0.4; rr = int(0.25 / g) + 1; yy, xx = np.ogrid[-rr:rr + 1, -rr:rr + 1]; disc = xx * xx + yy * yy <= (0.25 / g) ** 2
        def body(hs):
            b = np.zeros(len(base), bool)
            for h in np.arange(0.45, 1.8, 0.15): b |= inside(hs, np.column_stack([base, np.full(len(base), s.fz + h)]), 0)
            return b.reshape(len(X), len(Z))
        wall = body(s.walls); things = body([h for q, l in zip(H, low) if not l for h in q])
        at = lambda p: (min(max(int((p[0] - x0) / g), 0), len(X) - 1), min(max(int((p[1] - z0) / g), 0), len(Z) - 1))
        def reach(b):
            ok = fl & ~ndimage.binary_dilation(b, structure=disc); L, _ = ndimage.label(ok); l = L[at(s.p["seed"])]; return (L == l) if l else np.zeros_like(ok)
        s.before, s.after = reach(wall), reach(wall | things); s.grid = (X, Z); lost = s.before & ~s.after & ~ndimage.binary_dilation(things, structure=disc)
        s.note = "floor a man reaches: %.0f m2 bare, %.0f m2 furnished; %.1f m2 walled off" % (s.before.sum() * g * g, s.after.sum() * g * g, lost.sum() * g * g)
        if not s.before.any(): s.faults.append("the seed is not on free floor")
        if lost.sum() * g * g > 1.5: s.faults.append("%.1f m2 of floor can no longer be reached, near x %.1f z %.1f" % (lost.sum() * g * g, X[np.nonzero(lost)[0]].mean(), Z[np.nonzero(lost)[1]].mean()))
        for p in s.p.get("keep", []):
            i, j = at(p); r = int(0.5 / g)
            if not s.after[max(i - r, 0):i + r + 1, max(j - r, 0):j + r + 1].any(): s.faults.append("cannot reach %g,%g" % tuple(p))

def picture(pl, out, eye, at, fov, size=(1100, 700), cut=None, marks=True):
    """a picture with the game's own models; one-sided faces are left out from behind, as the game does. cut: plan from above, that many metres of wall"""
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt; from PIL import Image, ImageDraw
    W, Hh = size; img = np.ones((Hh, W, 3)) * [.62, .78, .95]; Zb = np.full((Hh, W), 1e9); eye = np.array(eye, float); at = np.array(at, float)
    if cut: f = np.array([0, 0, -1.]); u = pl.head(0); r = pl.head(90); x0, z0, x1, z1 = pl.p["box"]; k = min(W / (x1 - x0), Hh / (z1 - z0)) * .97
    else: f = (at - eye) / np.linalg.norm(at - eye); r = np.cross(f, [0, 0, 1]); r /= np.linalg.norm(r); u = np.cross(r, f); k = W / 2 / math.tan(math.radians(fov / 2))
    light = np.array([.35, .25, .9]); light /= np.linalg.norm(light); labels = []
    for idx, row in [(-1, r_) for _, r_ in pl.near] + [(i, r_) for i, r_ in enumerate(pl.rows) if r_]:
        V, F = vis(nm(row)); sc = row[11] if len(row) > 11 else 1
        if not len(V): continue      # nothing drawn (an invisible barrier)
        V = V @ rot(row).T * sc + np.array(row[1:4]); tri = np.array([(q[0], q[i], q[i + 1]) for q in F for i in range(1, len(q) - 1)])
        if not len(tri): continue
        T = V[tri]; mid = T.mean(1); keep = (np.abs(mid - (at if cut else eye))[:, :2].max(1) < 45) & (T[:, :, 2].max(1) > pl.fz - 1.5)
        if cut: keep &= T[:, :, 2].min(1) < pl.fz + cut
        T = T[keep]; N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); l = np.linalg.norm(N, axis=1); T = T[l > 1e-9]; N = N[l > 1e-9] / l[l > 1e-9, None]
        # binarized faces are wound so that the outside normal is -N here
        front = ((N @ -f) if cut else -np.einsum("ij,ij->i", N, T[:, 0] - eye)) * SIGN > 0; T = T[front]; N = N[front]
        if cut: T = T.copy(); over = T[:, :, 2].min(1) > pl.fz + cut; T = T[~over]; N = N[~over]
        Q = (T - (at if cut else eye)) @ np.stack([r, u, f], 1); col = np.array([.80, .78, .74]) if idx < 0 else np.array(plt.cm.tab20(idx % 20)[:3])
        if idx >= 0: labels.append((idx, (np.array(row[1:4]) - (at if cut else eye)) @ np.stack([r, u, f], 1)))
        sh = 0.4 + 0.6 * np.abs(N @ light)
        for q3, s_ in zip(Q, sh):
            if cut: poly = [(W / 2 + k * p[0], Hh / 2 - k * p[1], 100 + p[2]) for p in q3]; persp = False
            else:
                pts = []; persp = True
                for a_, b_ in zip(q3, np.roll(q3, -1, 0)):
                    if a_[2] >= .05: pts.append(a_)
                    if (a_[2] >= .05) != (b_[2] >= .05): pts.append(a_ + (b_ - a_) * (.05 - a_[2]) / (b_[2] - a_[2]))
                poly = [(W / 2 + k * p[0] / p[2], Hh / 2 - k * p[1] / p[2], p[2]) for p in pts]
            for i in range(1, len(poly) - 1):
                p = np.array([poly[0], poly[i], poly[i + 1]]); a0, b0 = np.maximum(0, np.floor(p[:, :2].min(0))).astype(int); a1 = int(min(W - 1, p[:, 0].max() + 1)); b1 = int(min(Hh - 1, p[:, 1].max() + 1))
                if a0 > a1 or b0 > b1: continue
                dd = (p[1, 0] - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (p[1, 1] - p[0, 1])
                if abs(dd) < 1e-9: continue
                X, Y = np.meshgrid(np.arange(a0, a1 + 1), np.arange(b0, b1 + 1)); a = ((X - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (Y - p[0, 1])) / dd; b = ((p[1, 0] - p[0, 0]) * (Y - p[0, 1]) - (X - p[0, 0]) * (p[1, 1] - p[0, 1])) / dd
                ok = (a >= 0) & (b >= 0) & (a + b <= 1)
                if persp: z = 1 / np.where(ok, (1 - a - b) / p[0, 2] + a / p[1, 2] + b / p[2, 2], 1)
                else: z = (1 - a - b) * p[0, 2] + a * p[1, 2] + b * p[2, 2]
                ok &= z < Zb[b0:b1 + 1, a0:a1 + 1]; Zb[b0:b1 + 1, a0:a1 + 1][ok] = z[ok]; img[b0:b1 + 1, a0:a1 + 1][ok] = col * s_
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype("uint8")); dr = ImageDraw.Draw(im)
    if cut:                                          # walls (dark) and doors (red) cut at 1.2 m, low things in the building (grey) at 0.5 m, where no man walks in from the seed (hatched)
        x0, z0, x1, z1 = pl.p["box"]; st = 4; U = np.array([pl.w((i - W / 2) / k + (x0 + x1) / 2, 0, (Hh / 2 - j) / k + (z0 + z1) / 2)[:2] for j in range(0, Hh, st) for i in range(0, W, st)])
        for hs, h, colr in ((pl.walls, .5, (120, 120, 120)), (pl.walls, 1.2, (25, 25, 25)), (pl.doors, 1.2, (220, 40, 30))):
            for n_ in np.nonzero(inside(hs, np.column_stack([U, np.full(len(U), pl.fz + h)]), 0))[0]: w_ = len(range(0, W, st)); j, i = divmod(n_, w_); dr.rectangle([i * st, j * st, i * st + st - 1, j * st + st - 1], fill=colr)
        if not hasattr(pl, "after"): H_ = [hulls(r_) if r_ else [] for r_ in pl.rows]; pl.walk(H_, [bool(q) and max(P[:, 2].max() for P, _ in q) < pl.fz + .06 for q in H_])
        for i, j in zip(*np.nonzero(~pl.after)):
            if i % 6 == 0 and j % 6 == 0: X_, Z_ = pl.grid[0][i], pl.grid[1][j]; q_ = (W / 2 + k * (X_ - (x0 + x1) / 2), Hh / 2 - k * (Z_ - (z0 + z1) / 2)); dr.line([q_, (q_[0] + 5, q_[1] - 5)], fill=(150, 60, 160))
        px = lambda x, z: (W / 2 + k * (x - (x0 + x1) / 2), Hh / 2 - k * (z - (z0 + z1) / 2))
        for x in range(math.ceil(x0), int(x1) + 1): dr.line([px(x, z0), px(x, z1)], fill=(60, 60, 60) if x % 5 == 0 else (175, 175, 175)); x % 5 or dr.text(px(x, z0 + .4), "x%d" % x, fill=(200, 0, 0))
        for z in range(math.ceil(z0), int(z1) + 1): dr.line([px(x0, z), px(x1, z)], fill=(60, 60, 60) if z % 5 == 0 else (175, 175, 175)); z % 5 or dr.text(px(x0 + .1, z), "z%d" % z, fill=(200, 0, 0))
    if marks:
        for i, q in labels:
            if not cut and q[2] < .3: continue
            X, Y = (W / 2 + k * q[0], Hh / 2 - k * q[1]) if cut else (W / 2 + k * q[0] / q[2], Hh / 2 - k * q[1] / q[2])
            if 0 < X < W and 0 < Y < Hh and (cut or Zb[int(Y), int(X)] > q[2] - .6): dr.text((X - 4, Y - 5), str(i), fill=(0, 0, 0))
    im.save(out)
SIGN = -1

def centre(pl): x0, z0, x1, z1 = pl.p["box"]; c = pl.w((x0 + x1) / 2, 0, (z0 + z1) / 2); c[2] = pl.fz; return c
def plan_of(pl, out): c = centre(pl); x0, z0, x1, z1 = pl.p["box"]; s = 1600 / max(x1 - x0, z1 - z0); picture(pl, out, c, c, 0, (int(s * (x1 - x0)), int(s * (z1 - z0))), cut=2.1)
def draw(name, out, only=None):
    from concurrent.futures import ProcessPoolExecutor
    os.makedirs(out, exist_ok=True); pl = Place(name); jobs = [("plan", None)] + [("view%02d" % i, v) for i, v in enumerate(pl.p["views"])]
    with ProcessPoolExecutor(5) as ex:
        for x in [ex.submit(one, name, out + "/" + n + ".png", v) for n, v in jobs if not only or only in n]: print(x.result())
def one(name, out, v):
    pl = Place(name)
    if v is None: plan_of(pl, out)
    else:
        e, a = pl.w(v[0], 0, v[1]), pl.w(v[3], 0, v[4]); e[2] = pl.fz + v[2]; a[2] = pl.fz + v[5]; picture(pl, out, e, a, v[6] if len(v) > 6 else 85)
    return out
def emit():
    rows = []; hung = []; dip = []; bad = 0
    for f in sorted(glob.glob(BASE + "/places/*.json")):
        n = os.path.basename(f)[:-5]
        for h in range(len(json.load(open(f))["hosts"])):
            pl = Place(n, h); q = pl.check(); bad += len(q); print(n, h, len(pl.rows), "objects;", pl.note, *q, sep="\n  ")
            hung += [len(rows) + i for i, t in enumerate(pl.p["items"]) if t.get("wall") and pl.rows[i]]; assert all(pl.rows), "a row is missing"
            dip += [[len(rows) + i, round(abs(z - pl.rows[i][3] - float(vis(pl.rows[i][0])[0][:, 1].min())), 3)] for i, z in pl.zs.items()]
            rows += [[r[0].replace("/", "\\")] + [round(float(v), 3) for v in r[1:10]] + r[10:] for r in pl.rows if r]
    if bad: sys.exit("%d faults, nothing written" % bad)
    dip = [d for d in dip if d[1] > .01]
    json.dump(dict(rows=rows, hung=hung, dip=dip), open(BASE + "/furniture.json", "w"), separators=(",", ":")); print(len(rows), "objects written,", len(hung), "of them hang on a wall,", len(dip), "stand on a drawn surface over 1 cm off the solid one")
def selftest(name=None):
    P = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float); h = [(P, scene.ConvexHull(P).equations)]
    assert inside(h, np.array([[.5, .5, .5], [1.5, .5, .5]])).tolist() == [True, False] and tops(h, [], np.array([[.5, .5], [3, 3]]), 2).round(3).tolist() == [1, -1e9] and tops(h, [], np.array([[.5, .5]]), .9)[0] == -1e9
    if name:                                         # with the models and a place: it passes as it is, and fails with a piece pushed through a drawn wall
        pl = Place(name); assert not pl.check(), pl.faults
        i = next(n for n, t in enumerate(pl.p["items"]) if not t.get("wall") and t.get("y", 0) < .3); r = pl.rows[i]; T = pl.drawn(); T = T[(T[:, :, 2].min(1) < pl.fz + .6) & (T[:, :, 2].max(1) > pl.fz + 1.2)]
        k = T[np.linalg.norm(T.mean(1)[:, :2] - r[1:3], axis=1).argmin()].mean(0); v = k[:2] - r[1:3]; k[:2] -= .3 * v / max(np.linalg.norm(v), 1e-6); q = (k - pl.o) @ pl.M; p = json.loads(json.dumps(pl.p)); p["items"][i].update(x=float(q[0]), z=float(q[2]))
        assert any("behind a drawn wall" in f for f in Place(name, 0, p).check()), "a piece in a wall went unseen"
        p = json.loads(json.dumps(pl.p)); p["items"][i]["y"] = 1.5; assert any("fell to" in f for f in Place(name, 0, p).check()), "a piece with nothing under it went unseen"
        j = next((n for n, t in enumerate(pl.p["items"]) if t["c"].endswith(".p3d")), None)      # a model named in a way the game does not know
        if j is not None: p = json.loads(json.dumps(pl.p)); p["items"][j]["c"] = p["items"][j]["c"].split("/", 1)[1]; assert any("will not find" in f for f in Place(name, 0, p).check()), "a wrong model path went unseen"
    print("selftest ok")
if __name__ == "__main__":
    c, a = (sys.argv[1:] + ["selftest"])[0], sys.argv[2:]
    if c == "check":
        for n, h in ((n, h) for n in a for h in range(len(json.load(open("%s/places/%s.json" % (BASE, n)))["hosts"]))):      # every building the file names
            pl = Place(n, h); q = pl.check(); print(n, "host", h, "|", len(pl.rows), "objects |", pl.note, "|", "%d faults" % len(q) if q else "OK"); [print("  ", x) for x in q]
    elif c == "draw": draw(a[0], os.path.abspath(a[1]) if a[1][0] == "/" else a[1], *a[2:3])
    elif c == "plan":
        x, y, f = map(float, a[:3]); k, r = min(CITY, key=lambda kr: math.hypot(kr[1][1] - x, kr[1][2] - y)); lo, hi = extent(nm(r)); print(k, nm(r), "floor in the world %.2f" % (r[3] + f))
        plan_of(Place("plan", 0, dict(hosts=[[r[1], r[2]]], floor=f, box=[float(lo[0]) - 1, float(lo[2]) - 1, float(hi[0]) + 1, float(hi[2]) + 1], seed=[0, 0], items=[], views=[])), a[3])
    elif c == "emit": emit()
    elif c == "size":
        for n in a: print(n, "missing" if not path(n) else "%.2f x %.2f x %.2f m (x from %.2f, z from %.2f)" % (*(extent(n)[1] - extent(n)[0]), extent(n)[0][0], extent(n)[0][2]))
    else: selftest(*a[:1])
