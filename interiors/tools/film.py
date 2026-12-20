"""Moving pictures of a furnished room, drawn on the graphics chip from the game's own model shapes (colours are ours: the server has no textures).
  film.py PLACE OUT.mp4 [HOST]      the standard film of one place (make, at the end)
  Film(out.mp4) as f: f.caption(...); f.shot(stage, seconds, camera, ...)      for a film of your own
Needs numpy, pillow, moderngl, imageio-ffmpeg. Units: the host building's frame (x right, y front, z up), metres, 0 = the floor."""
import math, re, subprocess
import numpy as np
import moderngl, imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont
import furnish as F
W, H, BAND, FPS = 1920, 1080, 150, 30; VH = H - BAND; INK = (20, 24, 29)
LOOKS = (("flower|plant|ficus", (86, 128, 66)), ("bagfence|sacks|sandbag", (176, 152, 108)), ("rug|carpet", (134, 62, 56)), ("sofa|armchair", (126, 66, 52)), ("pillow|bodybag|rollersystem|toilet|basin|sink|white", (222, 222, 216)),
         ("sleeping_bag_blue|stretcher", (70, 104, 150)), ("sleeping", (112, 104, 66)), ("bed|postel", (196, 188, 170)), ("extinguisher", (178, 42, 36)), ("gastank", (70, 120, 110)), ("mapboard|map_|board|poster|picture|hanger", (214, 198, 150)), ("screen|tv|phone|keyboard|radio|officechair", (62, 66, 72)),
         ("canister|cooler|dispenser|wheelie", (84, 122, 142)), ("radiator|rack|cabinet|locker|intraven|light|clock|icebox|fridge|trash", (172, 178, 180)), ("pot_01", (150, 148, 142)), ("paperbox|box|luggage|suitcase|case", (150, 112, 74)), ("table|desk|chair|bench|shelves|piano|wood|dhangar", (146, 100, 60)))
look = lambda n: next((c for k, c in LOOKS if re.search(k, n.split("/")[-1], re.I)), (160, 140, 118))
ease = lambda t: (lambda t: t * t * (3 - 2 * t))(min(max(t, 0.0), 1.0))
mix = lambda a, b, t: np.array(a, float) * (1 - t) + np.array(b, float) * t
VS = """#version 330
in vec3 p; in vec3 n; in vec3 c; uniform mat4 vp; uniform mat4 sun; uniform vec3 move; uniform vec3 pivot; uniform mat2 spin; out vec3 P; out vec3 N; out vec3 C; out vec4 S;
void main(){ vec3 q = p - pivot; q.xy = spin * q.xy; P = q + pivot + move; N = vec3(spin * n.xy, n.z); C = c; S = sun * vec4(P + N * 0.015, 1); gl_Position = vp * vec4(P, 1); }"""
FS = """#version 330
in vec3 P; in vec3 N; in vec3 C; in vec4 S; uniform vec3 eye; uniform vec4 tint; uniform float top; uniform vec4 box; uniform float fog; uniform sampler2DShadow sh; uniform vec3 ink; out vec4 o;
void main(){ if (dot(N, eye - P) <= 0.0 || P.z > top || P.x < box.x || P.x > box.z || P.y < box.y || P.y > box.w) discard;
 float s = 0.0; vec3 q = S.xyz / S.w * 0.5 + 0.5; if (q.x > 0.0 && q.x < 1.0 && q.y > 0.0 && q.y < 1.0) { for (int i = -2; i <= 2; i++) for (int j = -2; j <= 2; j++) s += texture(sh, vec3(q.xy + vec2(i, j) / 2048.0, q.z - 0.0008)); s /= 25.0; } else s = 1.0;
 float l = 0.46 + 0.16 * N.z + 0.10 * N.x + 0.42 * max(dot(N, normalize(vec3(-0.32, -0.42, 0.85))), 0.0) * (0.35 + 0.65 * s) - 0.16 * (1.0 - s) * max(N.z, 0.0);
 vec3 a = mix(C, tint.rgb, tint.a) * l; o = vec4(mix(a, ink, 1.0 - exp(-fog * distance(P, eye))), 1); }"""
FD = "#version 330\nvoid main(){}"

def persp(eye, at, fov, w=W, h=VH):
    eye, at = np.array(eye, float), np.array(at, float); f = (at - eye) / np.linalg.norm(at - eye); up = [0, 0, 1] if abs(f[2]) < .999 else [0, 1, 0]; r = np.cross(f, up); r /= np.linalg.norm(r); u = np.cross(r, f)
    V = np.eye(4); V[0, :3], V[1, :3], V[2, :3] = r, u, -f; V[:3, 3] = -V[:3, :3] @ eye; k = 1 / math.tan(math.radians(fov / 2)); n, z = .05, 400
    P = np.zeros((4, 4)); P[0, 0], P[1, 1], P[2, 2], P[2, 3], P[3, 2] = k, k * w / h, -(z + n) / (z - n), -2 * z * n / (z - n), -1; return P @ V

class Stage:
    """a place (furnish.Place) as drawable pieces; room = [x0, y0, x1, y1] what is shown of the building, top = where it is cut open, open = the door leaves are left out"""
    def __init__(s, film, place, room=None, top=99.0, only_host=False, open=False):
        s.f, s.pl, s.room, s.top = film, place, room or [-999, -999, 999, 999], top; s.M = place.M; s.o = place.o
        B = [s.mesh(r, (196, 190, 178) if r is place.h else (150, 148, 142), place.doors if open else ()) for _, r in place.near if not only_host or r is place.h]
        s.build = s.vao(np.concatenate([b for b in B if len(b)])); s.items = []
        for r in place.rows:
            m = s.mesh(r, look(r[0])); s.items.append((s.vao(m), m[:, :3].min(0), m[:, :3].max(0)))
    def mesh(s, row, colour, doors=()):
        V, Fs = F.vis(F.nm(row)); V = V @ F.rot(row).T * (row[11] if len(row) > 11 else 1) + np.array(row[1:4], float); I = np.array([(q[0], q[i], q[i + 1]) for q in Fs for i in range(1, len(q) - 1)])
        for P, E in doors: c = V[I].mean(1); I = I[~((c @ E[:, :3].T + E[:, 3] <= .1).all(1) & (c[:, 2] > P[:, 2].min() + .05))]      # drawn faces within 10 cm of a door's solid part: the leaf and its handle
        V = (V - s.o) @ s.M; V = np.column_stack([V[:, 0], V[:, 2], V[:, 1] - s.pl.p["floor"]]); T = V[I]; T = T[(np.abs(T.mean(1)[:, :2] - np.array(s.centre())) < 60).all(1)]
        N = -np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); l = np.linalg.norm(N, axis=1); T, N = T[l > 1e-9], N[l > 1e-9] / l[l > 1e-9, None]
        # world (east, north, up) and (right, front, up) have the same hand, so the winding keeps its meaning
        return np.concatenate([T.reshape(-1, 3), np.repeat(N, 3, 0), np.tile(np.array(colour) / 255, (len(T) * 3, 1))], 1).astype("f4")
    def flat(s, V, colour): return s.vao(np.concatenate([V, np.tile([0, 0, 1], (len(V), 1)), np.tile(np.array(colour) / 255, (len(V), 1))], 1).astype("f4"))
    def ground(s, z=-0.08, r=300): s.under = s.flat(np.array([[-r, -r, z], [r, -r, z], [r, r, z], [-r, -r, z], [r, r, z], [-r, r, z]], float), (92, 96, 88)); return s
    def reach(s):
        """green tiles where a man still gets to, from the tool's own walk check"""
        pl = s.pl
        if not hasattr(pl, "after"): pl.check()
        X, Z = pl.grid; I, J = np.nonzero(pl.after); h = (X[1] - X[0]) * .36; q = np.array([[-h, -h, 0], [h, -h, 0], [h, h, 0], [-h, -h, 0], [h, h, 0], [-h, h, 0]])
        s.over = s.flat((np.column_stack([X[I], Z[J], np.full(len(I), .04)])[:, None, :] + q[None]).reshape(-1, 3), (64, 176, 98)); return s
    def centre(s): x0, z0, x1, z1 = s.pl.p["box"]; return [(x0 + x1) / 2, (z0 + z1) / 2]
    def vao(s, m): b = s.f.gl.buffer(m.tobytes()); return s.f.gl.vertex_array(s.f.prog, [(b, "3f 3f 3f", "p", "n", "c")]), s.f.gl.vertex_array(s.f.dark, [(b, "3f 24x", "p")])

class Film:
    def __init__(s, out):
        s.gl = moderngl.create_context(standalone=True, backend="egl"); s.prog = s.gl.program(VS, FS); s.dark = s.gl.program(VS, FD)
        s.ms = s.gl.framebuffer([s.gl.renderbuffer((W, VH), 3, samples=8)], s.gl.depth_renderbuffer((W, VH), samples=8)); s.one = s.gl.framebuffer([s.gl.renderbuffer((W, VH), 3)])
        s.dep = s.gl.depth_texture((2048, 2048)); s.dep.compare_func = "<="; s.sfb = s.gl.framebuffer(depth_attachment=s.dep); s.n = 0; s.cap = ("", "", ""); s.last = None; s.since = 0
        s.ff = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "19", "-preset", "medium", "-threads", "6", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
        s.gl.enable(moderngl.DEPTH_TEST)
    def __enter__(s): return s
    def __exit__(s, *a):
        s.ff.stdin.close()
        if s.ff.wait(): raise RuntimeError("the encoder failed")
    font = staticmethod(lambda size, bold=False: ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if bold else ""), size))
    def set(s, prog, **kw):
        for k, v in kw.items():
            if k in prog: prog[k].write(np.array(v, "f4").tobytes())
    def view(s, st, eye, at, fov=70, state=None, w=W, h=VH, fog=0.0, over=0.0):
        """one picture. state(i) -> None hidden, or (shift xyz, turn degrees, tint rgba)"""
        show = [(v, lo, hi, (state(i) if state else ((0, 0, 0), 0, (0, 0, 0, 0)))) for i, (v, lo, hi) in enumerate(st.items)]; show = [q for q in show if q[3]]
        c = np.array([at[0], at[1], 0.0]); d = np.array([-.32, -.42, .85]); d /= np.linalg.norm(d); r = np.cross(-d, [0, 1, 0]); r /= np.linalg.norm(r); u = np.cross(r, -d); R = 9.0
        S = np.eye(4); S[0, :3], S[1, :3], S[2, :3] = r / R, u / R, -d / 20; S[:3, 3] = -S[:3, :3] @ c; sun = S.T
        def put(prog, k, q):
            shift, turn, tint = q[3]; a = math.radians(turn); s.set(prog, move=shift, pivot=[*((q[1] + q[2]) / 2)[:2], 0], spin=[math.cos(a), math.sin(a), -math.sin(a), math.cos(a)], tint=[*[t / 255 for t in tint[:3]], tint[3]]); q[0][k].render()
        s.sfb.use(); s.gl.viewport = (0, 0, 2048, 2048); s.sfb.clear(depth=1.0); s.set(s.dark, vp=sun, sun=sun)
        for q in show: put(s.dark, 1, q)
        s.ms.use(); s.gl.viewport = (0, 0, w, h); s.ms.clear(*[i / 255 for i in INK]); s.dep.use(0)
        s.set(s.prog, vp=persp(eye, at, fov, w, h).T, sun=sun, eye=eye, top=st.top, box=st.room, fog=fog, ink=[i / 255 for i in INK], move=[0, 0, 0], pivot=[0, 0, 0], spin=[1, 0, 0, 1], tint=[0, 0, 0, 0]); st.build[0].render(); s.set(s.prog, top=99.0, box=[-999, -999, 999, 999])
        for q in show: put(s.prog, 0, q)
        s.set(s.prog, move=[0, 0, 0], pivot=[0, 0, 0], spin=[1, 0, 0, 1], tint=[0, 0, 0, 0])
        if getattr(st, "under", None): st.under[0].render()
        if over and getattr(st, "over", None): s.set(s.prog, tint=[.74, .72, .67, 1 - over]); st.over[0].render()
        s.gl.copy_framebuffer(s.one, s.ms); return np.frombuffer(s.one.read((0, 0, w, h), 3, alignment=1), "u1").reshape(h, w, 3)[::-1]
    def caption(s, step, title, text=""):
        if (step, title, text) != s.cap: s.cap = (step, title, text); s.since = s.n; s.last = None
    def band(s):
        if s.last is None:
            im = Image.new("RGB", (W, BAND), INK); d = ImageDraw.Draw(im); x = 60
            if s.cap[0]: d.text((x, 34), s.cap[0], font=s.font(64, True), fill=(232, 170, 66)); x += d.textlength(s.cap[0], font=s.font(64, True)) + 40
            d.text((x, 28 if s.cap[2] else 46), s.cap[1], font=s.font(42, True), fill=(242, 240, 234)); d.text((x, 88), s.cap[2], font=s.font(29), fill=(176, 180, 184)); s.last = np.array(im)
        t = ease((s.n - s.since) / 8); return (s.last * t + np.array(INK) * (1 - t)).astype("u1")
    def push(s, top, draw=None):
        """top: the picture over the caption band; draw(ImageDraw) writes on it"""
        if draw: im = Image.fromarray(top); draw(ImageDraw.Draw(im, "RGBA")); top = np.array(im)
        s.ff.stdin.write(np.concatenate([top, s.band()]).tobytes()); s.n += 1
    def shot(s, st, secs, cam, state=None, draw=None, fog=0.0, over=None):
        """cam(t) -> eye, at, fov; state(i, t), draw(canvas, t), over(t) = how much of the reachable floor shows; t = seconds from the start of the shot"""
        for k in range(int(secs * FPS)):
            t = k / FPS; eye, at, fov = cam(t); s.push(s.view(st, eye, at, fov, (lambda i: state(i, t)) if state else None, fog=fog, over=over(t) if over else 0), (lambda d: draw(d, t)) if draw else None)
    def grid(s, st, views, secs, names=None):
        """four views at once, each drifting a little sideways. views: [ex, ey, eye height, ax, ay, height looked at, fov]"""
        for k in range(int(secs * FPS)):
            t = k / FPS; top = np.zeros((VH, W, 3), "u1"); top[:] = INK
            for n, v in enumerate(views[:4]):
                e, a = np.array(v[:3], float), np.array(v[3:6], float); d = a - e; r = np.array([d[1], -d[0], 0]) / max(math.hypot(d[0], d[1]), 1e-6); e = e + r * .22 * math.sin(t * 1.1 + n)
                top[(n // 2) * (VH // 2) + 3:(n // 2 + 1) * (VH // 2) - 3, (n % 2) * (W // 2) + 3:(n % 2 + 1) * (W // 2) - 3] = s.view(st, e, a, v[6] if len(v) > 6 else 80, w=W // 2 - 6, h=VH // 2 - 6)
            s.push(top, (lambda d: [label(d, ((n % 2) * (W // 2) + 22, (n // 2) * (VH // 2) + 18), names[n]) for n in range(min(4, len(names)))]) if names else None)
    def card(s, lines, secs):
        """words on a dark frame: [(text, size, bold, rgb), ...]"""
        im = Image.new("RGB", (W, VH), INK); d = ImageDraw.Draw(im); y = VH / 2 - sum(q[1] * 1.6 for q in lines) / 2
        for text, size, bold, rgb in lines: d.text(((W - d.textlength(text, font=s.font(size, bold))) / 2, y), text, font=s.font(size, bold), fill=rgb); y += size * 1.6
        for _ in range(int(secs * FPS)): s.push(np.array(im))

def label(d, xy, text, size=28, fill=(242, 240, 234), bg=(20, 24, 29, 215)):
    f = Film.font(size, True); w = d.textlength(text, font=f); d.rounded_rectangle([xy[0] - 12, xy[1] - 8, xy[0] + w + 12, xy[1] + size + 10], 8, fill=bg); d.text(xy, text, font=f, fill=fill)

def project(eye, at, fov, p):
    """a point of the stage -> where it is in the picture"""
    c = persp(eye, at, fov) @ np.array([*p, 1.0]); return (c[0] / c[3] + 1) / 2 * W, (1 - c[1] / c[3]) / 2 * VH

def drop(per, start=0.4, fall=0.5, height=2.2):
    """pieces come down one after the other"""
    def state(i, t):
        u = (t - start - i * per) / fall
        return None if u < 0 else ((0, 0, height * (1 - ease(u)) ** 2), 0, (0, 0, 0, 0))
    return state

def orbit(c, r, h, a0, speed=0.10, fov=46, look=0.3):
    return lambda t: ([c[0] + r * math.cos(a0 + t * speed), c[1] + r * math.sin(a0 + t * speed), h], [c[0], c[1], look], fov)

def keys(K):
    """camera through key moments [(second, eye, at, fov), ...], eased"""
    def cam(t):
        i = max([n for n, k in enumerate(K) if k[0] <= t] or [0]); a = K[i]; b = K[min(i + 1, len(K) - 1)]; u = ease((t - a[0]) / max(b[0] - a[0], 1e-6))
        return mix(a[1], b[1], u), mix(a[2], b[2], u), float(mix(a[3], b[3], u))
    return cam

def walk(pl, stops, g=0.08):
    """a way a man can walk past the furniture through the given spots [(x, z), ...] -> points every 8 cm, rounded"""
    from scipy import ndimage
    from collections import deque
    if not hasattr(pl, "after"): pl.check()
    X, Z = pl.grid; ok = pl.after; room = ndimage.distance_transform_edt(ok); free = np.argwhere(ok); near = lambda p: tuple(free[((free - [(p[0] - X[0]) / g, (p[1] - Z[0]) / g]) ** 2).sum(1).argmin()]); out = []
    import heapq
    for a, b in zip(stops, stops[1:]):
        a, b = near(a), near(b); D = {b: 0}; N = {}; hq = [(0, b)]
        while hq:
            d, q = heapq.heappop(hq)
            if q == a: break
            if d > D[q]: continue
            for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                m = (q[0] + i, q[1] + j)
                if 0 <= m[0] < ok.shape[0] and 0 <= m[1] < ok.shape[1] and ok[m]:
                    e = d + math.hypot(i, j) * (1 + 6 / (1 + room[m]))
                    if e < D.get(m, 1e9): D[m] = e; N[m] = q; heapq.heappush(hq, (e, m))
        q = a
        while q != b: out.append((X[q[0]], Z[q[1]])); q = N[q]
    P = np.array(out); k = 15; Q = np.pad(P, ((k, k), (0, 0)), "edge"); return np.array([Q[i:i + 2 * k + 1].mean(0) for i in range(len(P))])

def along(P, secs, look=26, h=1.65, dip=-0.45, fov=78):
    """camera walking down a way"""
    def cam(t):
        u = min(t / secs, 1) * (len(P) - 1 - look); i = int(u); f = u - i; p = mix(P[i], P[min(i + 1, len(P) - 1)], f); a = np.array(P[min(i + 8, len(P) - 1):i + look + 14]).mean(0); d = a - p; d = d / max(np.linalg.norm(d), .2) * 2
        return [p[0], p[1], h], [p[0] + d[0], p[1] + d[1], h + dip], fov
    return cam


def make(name, out, host=0):
    """the standard film of one place: furnishing, the walk check, four corners, a walk through"""
    pl = F.Place(name, host); faults = pl.check(); p = pl.p; x0, z0, x1, z1 = p["box"]; c = [(x0 + x1) / 2, (z0 + z1) / 2]; R = max(x1 - x0, z1 - z0); n = len(pl.rows); per = min(.35, 7.0 / max(n, 1))
    with Film(out) as f:
        cut = Stage(f, pl, [x0, z0, x1, z1], 2.4).reach(); full = Stage(f, pl); cam = orbit(c, R * .8, R * .75, -2.2)
        f.caption("1", p.get("title", name), "%d pieces, each set down on the surface under it" % n); f.shot(cut, 1.5 + n * per, cam, drop(per))
        f.caption("2", "Can a man still get everywhere?", pl.note + (" - check OK" if not faults else " - %d faults: %s" % (len(faults), faults[0])))
        f.shot(cut, 4, lambda t: cam(t + 1.5 + n * per), over=lambda t: ease(t / 1.2))
        v = [[q[0], q[1], q[2], q[3], q[4], q[5]] + q[6:7] for q in p.get("views", [])]
        for k in range(0, min(len(v), 8) - 3, 4): f.caption("3", "Seen from every corner", "views %d to %d of %d" % (k + 1, k + 4, len(v))); f.grid(full, v[k:k + 4], 3)
        P = walk(pl, [p["seed"]] + p.get("keep", [])[:5])
        if len(P) * .08 > 12: f.caption("4", "Walked through", "eye height 1.65 m, along a way the walk check found, doors open"); f.shot(Stage(f, pl, open=True), min(max(len(P) * .08 / 1.5, 4), 14), (lambda secs: along(P, secs))(min(max(len(P) * .08 / 1.5, 4), 14)))
    return faults

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3: sys.exit("film.py PLACE OUT.mp4 [HOST]")
    print(sys.argv[2], make(sys.argv[1], sys.argv[2], int((sys.argv[3:] + [0])[0])) or "check OK")
