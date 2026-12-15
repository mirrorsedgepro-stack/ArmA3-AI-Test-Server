#!/usr/bin/env python3
"""The private test bed: one command for every test setup of the Arma server. Never the live one.

  bed.py up <profile> [--mod DIR | --no-mod] [--bridge PBO] [--workshop ID ...] [--localmod DIR ...] [--hc N] [--idle MIN]
  bed.py run <file.sqf | -> [timeout s] [--label NAME]      run a script, print what it reports ([tag, data] call CHRT_out)
  bed.py scenario <name> [args]          a packaged test from test/scenarios (bed.py scenario lists them)
  bed.py modcheck [--workshop ID ...] [--localmod DIR ...] [--hc N]    is a mod safe to add? (starts and stops its own servers)
  bed.py fetch ID ...                    download Workshop items into the test copy only
  bed.py status [--all [--json]] | doctor [--fix] | errors | report [run folder | --all] | down | selftest

Profiles:
  map        plain test mission (test/mission), map mods only; give --mod DIR or --no-mod unless build is set
  antistasi  Antistasi Ultimate's own mission before a campaign starts (markers, route list)
  live       the live server's mod list and bridge with a fresh copy of the live save, no network
  inspect    test/inspect, joinable from the LAN and Tailscale (for a person with a game client)

It stops itself after --idle minutes (default 20) without a command. docs/TESTBED.md has the rest.
"""
import shutil, datetime, fcntl, json, os, re, secrets, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
from pathlib import Path
from contextlib import contextmanager
import tomllib


def settings(overrides):
    def merge(base, changes, prefix=""):
        for key, value in changes.items():
            if key not in base: sys.exit("unknown setting: " + prefix + key)
            if type(value) != type(base[key]) or (isinstance(value, list) and not all(isinstance(x, str) for x in value)):
                sys.exit("invalid setting: " + prefix + key)
            if isinstance(value, dict): merge(base[key], value, prefix + key + ".")
            else: base[key] = value
        return base
    return merge(tomllib.loads(Path(HERE, "bed.example.toml").read_text()), overrides)


def valid_slot(value):
    return bool(re.fullmatch("[1-9][0-9]*", value))


config = Path(os.environ.get("CHR_BED_CONFIG", HERE + "/bed.toml"))
try:
    C = settings(tomllib.loads(config.read_text()) if config.exists() or "CHR_BED_CONFIG" in os.environ else {})
except (OSError, tomllib.TOMLDecodeError) as e:
    sys.exit(str(e))
LIVE = os.environ.get("CHR_BED_LIVE") or C["live"]
VOL = os.path.expanduser(C["volume"].replace("{live}", LIVE))
WORK = os.path.abspath(os.path.expanduser(C["work"]))
SLOT = os.environ.get("CHR_BED_SLOT", "1")
if not valid_slot(SLOT): sys.exit("CHR_BED_SLOT must be a positive integer without leading zeros")
_S = "" if SLOT == "1" else SLOT
ROOT = WORK + "/test" + _S
M = ROOT + "/merged"; Q = M + "/chrtest/q"; STATE = ROOT + "/bed.json"
NAME = "chrtest" + _S
IMAGE, CORES, PROFILES = C["image"], C["cores"], C["profiles"]
UID, GROUP = str(C["uid"]), C["group"]
USER = UID + ":" + str(C["gid"])
MOD = C["mod_folder"]
for part in [MOD, C["mission"], C["inspect_mission"], *(p["cfg"] for p in PROFILES.values())]:
    if not part or "/" in part or part in (".", ".."): sys.exit("invalid file name: " + part)
W = "steamapps/workshop/content/107410"
SIZE, FILES, TICK = 262144, 20000, 2


def environment(values):
    return [arg for value in values for arg in ("-e", value)]


# diag_log cuts a line at about 1,000 characters: long values go out in numbered parts and are joined here
PRE = '''private _chrtOut = {
	params ["_t", "_v"];
	private _s = if (_v isEqualType "") then { _v } else { str _v };
	isNil {
		CHRT_seq = (missionNamespace getVariable ["CHRT_seq", 0]) + 1;
		private _n = (ceil ((count _s) / 800)) max 1;
		for "_i" from 0 to _n - 1 do { diag_log text format ["CHRT@TOK|%1|%2|%3|%4|%5", CHRT_seq, _i, _n, _t, _s select [_i * 800, 800]] };
	};
};
["__fps", diag_fps] call _chrtOut;
private _chrtR = call {
'''
POST = '''
};
["__fps", diag_fps] call _chrtOut;
if (isNil "_chrtR") then { nil } else { _chrtR }
'''


def sh(*a, **kw):
    return subprocess.run(a, capture_output=True, text=True, errors="replace", **kw)


def sudo(*a, **kw):
    r = sh("sudo", "-n", *a, **kw)
    if r.returncode: sys.exit("sudo %s: %s" % (" ".join(a[:3]), r.stderr.strip()[:300]))
    return r.stdout


def running(name=NAME):
    return containers().get(name) in ("running", "restarting", "paused")


def logs(*args, name=NAME):
    r = sh("docker", "logs", *args, name)
    return (r.stdout + r.stderr).replace("\r", "").split("\n")


def state():
    return read_json(Path(STATE))


def install(src, dst, mode="644"):
    sudo("install", "-D", "-o", UID, "-g", GROUP, "-m", mode, src, dst)


def pack(srcdirs, dst, prefix):
    """Pack the files of the given folders (and single files as name=path) into one PBO in the overlay."""
    with tempfile.TemporaryDirectory() as t:
        for s in srcdirs:
            if "=" in s: n, p = s.split("=", 1); sh("cp", p, t + "/" + n)
            else: sh("cp", "-r", s + "/.", t)
        r = sh(sys.executable, REPO + "/tools/pbo.py", "pack", t, t + ".pbo", prefix)
        if r.returncode: sys.exit(r.stderr)
        install(t + ".pbo", dst); os.unlink(t + ".pbo")


# ---------- up, down, the idle watcher

LOCK = Path(WORK, "live.lock")


@contextmanager
def exclusive(folder):
    os.makedirs(folder, exist_ok=True)
    fd = os.open(folder, os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def process_start(pid):
    if not str(pid).isdigit(): return None
    try: return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError): return None


def busy_files(root, clean=False):
    for path in Path(root).glob("busy.*"):
        try: value = path.read_text().strip()
        except FileNotFoundError: continue
        active = value == process_start(path.name[5:])
        if clean and not active: path.unlink(missing_ok=True)
        yield path, active


def holder_message(h):
    return ("live profile held by slot {slot} since {since} "
            "(CHR_BED_SLOT={slot} test/bed.py down frees it)").format(**h)


def read_json(path):
    try: return json.loads(path.read_text())
    except FileNotFoundError: return None


def check_holder(h, is_running):
    if h and (is_running(h["container"]) or
              (h.get("starting") and process_start(h["starting"]) == h["start"])):
        sys.exit(holder_message(h))


def acquire(path, is_running, slot, name):
    with exclusive(path.parent):
        h = read_json(path)
        if h:
            check_holder(h, is_running)
            print("taking over stale live lock from slot", h["slot"])
            path.unlink()
        with path.open("x") as f:
            json.dump(dict(slot=slot, container=name, since=time.strftime("%F %T"),
                           starting=os.getpid(), start=process_start(os.getpid())), f)


def release(path, slot):
    with exclusive(path.parent):
        if (read_json(path) or {}).get("slot") == slot: path.unlink()


def write_state(st):
    with tempfile.NamedTemporaryFile("w", dir=ROOT, delete=False) as f:
        json.dump(st, f)
    os.replace(f.name, STATE)


@contextmanager
def step(name, timings=None, root=None):
    with open(Path(root or ROOT, "steps.log"), "a") as f:
        def log(event):
            print(time.strftime("%F %T"), os.getpid(), event, name, file=f, flush=True)
            os.fsync(f.fileno())
        log("start")
        start = time.monotonic()
        try: yield
        except BaseException:
            log("end FAILED")
            raise
        elapsed = round(time.monotonic() - start, 3)
        if timings is not None: timings[name] = elapsed
        log("end")


def containers():
    r = sh("docker", "ps", "-a", "--format", "{{.Names}} {{.State}}")
    if r.returncode: sys.exit("docker ps: " + r.stderr.strip())
    return dict(line.split() for line in r.stdout.splitlines() if line.strip())


def members(name, inventory):
    return [n for n in inventory if re.fullmatch(re.escape(name) + r"(-hc[0-9]+)?", n)]


def mounts():
    return {line.split()[1].replace(r"\040", " ") for line in Path("/proc/mounts").read_text().splitlines()}


def unmount():
    with step("verify containers gone"):
        if members(NAME, containers()): sys.exit("containers remain, retry bed.py down")
    with step("unmount"):
        if M in mounts() or os.path.ismount(M):
            r = sh("sudo", "-n", "umount", M)
            if r.returncode or M in mounts():
                sys.exit("unmount failed: " + r.stderr.strip() + " (retry bed.py down)")


def serialized(fn):
    def call(*args, **kwargs):
        with exclusive(ROOT):
            return fn(*args, **kwargs)
    return call


def cleanup(names):
    with step("remove containers"):
        for n in sorted(names, reverse=True):
            if n == LIVE: sys.exit("live server name conflicts with slot")
            with step("remove " + n):
                r = sh("docker", "rm", "-f", n)
                if r.returncode: sys.exit("docker rm: " + r.stderr.strip())
    unmount()
    with step("clear state"):
        list(busy_files(ROOT, clean=True))
        Path(STATE).unlink(missing_ok=True)


def mount():
    if not LIVE: sys.exit("set CHR_BED_LIVE or live in bed.toml")
    for d in ("upper", "work", "merged", "runs"): os.makedirs(ROOT + "/" + d, exist_ok=True)      # a new slot starts empty
    if M not in mounts() and not os.path.ismount(M):
        with step("mount overlay"):
            sudo("mount", "-t", "overlay", "overlay", "-o", "lowerdir=%s,upperdir=%s/upper,workdir=%s/work" % (VOL, ROOT, ROOT), M)
        sudo("chown", UID + ":" + GROUP, M)


def up(profile, mod=None, bridge=None, workshop=(), hc=0, idle=20, localmod=()):
    p = PROFILES.get(profile) or sys.exit("profile: one of " + ", ".join(PROFILES))
    if profile != "live" and not mod and not C["build"]:
        sys.exit("give --mod DIR or --no-mod (no build command is set)")
    if not LIVE: sys.exit("set CHR_BED_LIVE or live in bed.toml")
    if profile == "inspect" and SLOT != "1": sys.exit("inspect binds host ports: slot 1 only")
    if hc and profile == "map": sys.exit("the plain test mission has no headless client slot: use antistasi, live or inspect")
    live = profile == "live"; no_mod = mod == "none"
    mods = ""
    if live:
        top = [l for l in sh("docker", "top", LIVE, "-o", "pid,args").stdout.split("\n") if "arma3server_x64" in l and "-client" not in l]
        found = re.search(r'-mod="([^"]*)"', top[0]) if top else None
        mods = (found or sys.exit("the live server is not running: its mod list is read from its process"))[1]
    if NAME == LIVE: sys.exit("live server name conflicts with slot")
    if live:
        if no_mod: sys.exit("--no-mod is for the map profiles")
        if not os.path.isdir(ROOT):
            with exclusive(LOCK.parent):
                check_holder(read_json(LOCK), running)
    with exclusive(ROOT):
        if running(): sys.exit("a test server is already up (bed.py status); one at a time: bed.py down first")
        if live: acquire(LOCK, running, SLOT, NAME)
        try:
            start(profile, p, mods, mod, bridge, workshop, hc, idle, localmod)
        except BaseException:
            if live and not running(): release(LOCK, SLOT)
            raise


def start(profile, p, mods, mod, bridge, workshop, hc, idle, localmod):
    live = profile == "live"
    no_mod = mod == "none"
    timings = {}
    with step("cleanup", timings):
        inventory = containers()
        if inventory.get(NAME) in ("running", "paused", "restarting"): sys.exit("slot already running")
        names = members(NAME, inventory)
        if names or os.path.exists(STATE) or M in mounts() or os.path.ismount(M) or any(Path(ROOT).glob("busy.*")):
            print("cleaning stale slot", SLOT)
            cleanup(names)
        if not live: release(LOCK, SLOT)
    with step("mount", timings):
        # The live profile starts from the live files alone: drop earlier overrides and the old save copy.
        # Only with the overlay unmounted: deleting in its upper folder while mounted hangs the next start.
        if live:
            with step("delete upper overrides"):
                sudo("rm", "-rf", *(ROOT + "/upper/" + d for d in ("configs", "servermods", "mods")))
        mount()

        if not live:
            for name in ("map", "antistasi"):
                dst = M + "/" + PROFILES[name]["cfg"]
                if os.path.exists(dst): continue
                template = Path(HERE, "cfg", {"map": "chrtest_server.cfg", "antistasi": "chrant_server.cfg"}[name])
                cfg = template.read_text().replace("chrtest.chernarusredux", C["mission"])
                for key in ("password", "passwordAdmin"):
                    cfg = f'{key} = "{secrets.token_urlsafe()}";\n' + cfg
                sudo("install", "-o", UID, "-g", GROUP, "-m", "640", "/dev/stdin", dst, input=cfg)
    with step("mod", timings):
        mod_at = M + ("/mods" if live else "") + "/" + MOD + "/addons"
        with tempfile.TemporaryDirectory() as t:
            if mod == "none":
                mod = None
            elif not mod and not live:
                mod = t + "/" + MOD
                r = sh(*C["build"], mod)
                if r.returncode: sys.exit("build: " + r.stderr[-400:])
            if mod:
                pbos = [f for f in os.listdir(mod + "/addons") if f.endswith(".pbo")] or sys.exit("no .pbo in %s/addons" % mod)
                sudo("sh", "-c", 'rm -f "$1"/*.pbo "$1"/*.bisign', "-", mod_at)
                for f in pbos: install(mod + "/addons/" + f, mod_at + "/" + f)
            # the roads of the build under test, for the pictures (tools/draw.py): not always this checkout's plan
            shutil.rmtree(ROOT + "/mod_roads", ignore_errors=True)
            for f in ([f for f in pbos if "north" in f] if mod else []):
                sh(sys.executable, REPO + "/tools/pbo.py", "extract", mod + "/addons/" + f, "data/roads.*", ROOT + "/mod_roads")
        if bridge:
            if not live: sys.exit("--bridge goes with the live profile")
            install(bridge, M + "/servermods/@a3gm/addons/a3gm.pbo")
    with step("pack", timings):
        pack([HERE + "/queue_mod", "fn_init.sqf=" + HERE + "/mission/init.sqf"], M + "/@chrt_q/addons/chrt_q.pbo", "chrt_q")
        pack([HERE + "/mission"], M + "/mpmissions/" + C["mission"] + ".pbo", "")
    with step("queue", timings):
        sudo("rm", "-rf", M + "/chrtest/q"); sudo("install", "-d", "-m", "777", M + "/chrtest", Q)
        for n in range(1, FILES + 1):             # one sparse fixed-size file per command (test/mission/init.sqf)
            with open("%s/%d.sqf" % (Q, n), "wb") as f: f.truncate(SIZE)

    with step("settings", timings):
        # server settings. Lines with passwords are written, never printed.
        binds = ["127.0.0.1"]; password = ""
        if live:                                   # the live settings; no network, so no join password is needed
            cfg = sudo("cat", VOL + "/configs/main.cfg")
            cfg = re.sub(r'(?m)^\s*hostname\s*=.*$', 'hostname = "private test (not the real server)";', cfg)
            cfg = re.sub(r'(?m)^\s*password\s*=.*$', 'password = "";', cfg)
        elif profile == "inspect":                 # joinable from this machine's own networks, no join password
            sudo("rm", "-rf", M + "/mpmissions/" + C["inspect_mission"])
            pack([HERE + "/inspect"], M + "/mpmissions/" + C["inspect_mission"] + ".pbo", "")   # packed: a client that joins a folder mission crashed
            base = sudo("cat", M + "/" + PROFILES["map"]["cfg"])
            cfg = 'password = "";\nhostname = "chr inspection (private)";\n' + "\n".join(
                l for l in base.split("\n") if not re.match(r'(?i)\s*(password(Admin)?\s*=|class Missions|hostname)', l))
            cfg += '\nheadlessClients[] = {"127.0.0.1"}; localClient[] = {"127.0.0.1"}; requiredSecureId = 0;\n'
            cfg += 'class Missions { class T { template = "' + C["inspect_mission"] + '"; difficulty = "Regular"; }; };\n'
            binds += [a.split()[3].split("/")[0] for a in sh("ip", "-4", "-o", "addr", "show", "scope", "global").stdout.split("\n")
                      if a and not re.match(C["ignore_interfaces"], a.split()[1])]
        else:
            cfg = None
            found = re.search(r'(?m)^\s*password\s*=\s*"([^"]*)"', sudo("cat", M + "/" + p["cfg"]))
            password = found[1] if found else ""
        if cfg: sudo("install", "-o", UID, "-g", GROUP, "-m", "640", "/dev/stdin", M + "/" + p["cfg"], input=cfg)

    with step("docker", timings):
        base = ["docker", "run", "-d", "--cpuset-cpus", CORES, "--user", USER, *environment(C["env"]), "-v", M + ":/home/container", "-w", "/home/container",
                "--tmpfs", "/tmp:rw,exec,size=100M", "--entrypoint", C["entrypoint"]]
        extra = ""
        for i in workshop:                         # only what is on disk: bed.py fetch downloads into the test copy
            if not os.path.isdir("%s/%s/%s" % (M, W, i)): sys.exit("Workshop item %s is not on disk: test/bed.py fetch %s" % (i, i))
            if not live or "/%s;" % i not in mods + ";": extra += ";%s/%s" % (W, i)
        for n, d in enumerate(localmod):           # a mod folder of ours (has addons/), copied into the test copy
            sudo("rm", "-rf", "%s/@chrt_x%d" % (M, n)); sudo("cp", "-r", d, "%s/@chrt_x%d" % (M, n))
            sudo("chown", "-R", UID + ":" + GROUP, "%s/@chrt_x%d" % (M, n)); extra += ";@chrt_x%d" % n
        if live:
            port = C["live_port"]; mods += extra
            cmd = base + ["--name", NAME, "--memory", C["memory"], "--network", "none", IMAGE, "./arma3server_x64", "-limitFPS=50",
                          "-world=empty", "-cfg=/home/container/configs/basic.cfg", "-autoInit", "-mod=" + mods, "-config=" + p["cfg"],
                          "-port=%d" % port, "-name=antistasi_server", "-profiles=/home/container/configs/profiles", "-filePatching",
                          "-serverMod=servermods/@a3kf;servermods/@a3gm;@chrt_q"]
        else:
            port = C["port"]
            mods = ";".join(W + "/" + i for i in C["base_mods"] + p["ids"]) + extra + ("" if no_mod else ";" + MOD)
            # host ports only for slot 1 (inspect joins through them); a second bed would collide on them
            ports = [x for ip in binds for x in ("-p", f"{ip}:{port}-{port+3}:{port}-{port+3}/udp")] if SLOT == "1" else []
            cmd = base + ["--name", NAME, "--memory", C["memory"]] + ports + [IMAGE, "./arma3server_x64", f"-port={port}", "-config=" + p["cfg"],
                          "-cfg=configs/basic.cfg", "-profiles=testprofiles", "-name=chrtest", "-filePatching", "-autoInit", "-limitFPS=50",
                          "-world=empty", "-mod=" + mods + (";@chrt_q" if p["queue_mod"] else "")]
        t0 = time.time()
        r = sh(*cmd)
        if r.returncode: sys.exit("docker run: " + r.stderr.strip()[-400:])
    with step("boot", timings):
        run_dir = "%s/runs/%s-%s" % (ROOT, time.strftime("%Y%m%d-%H%M%S"), profile); os.makedirs(run_dir)
        st = dict(profile=profile, modified=bool(mod or bridge), started=t0, idle=idle, hc=hc, run=run_dir, port=port, binds=binds, added=extra,
                  mods=mods.replace(extra, "") if extra else mods)
        write_state(st)
        while not any("CHRT|boot|" in l for l in logs()):
            if not running(): sys.exit("the test server stopped while starting:\n" + "\n".join(logs("--tail", "15")))
            if time.time() - t0 > 900: sys.exit("no boot line after 15 minutes (bed.py down to stop it)")
            time.sleep(5)
        st["boot_s"] = round(time.time() - t0); write_state(st)
    with step("clients", timings):
        for i in range(hc):                        # real headless clients, like the live server's
            if LIVE == "%s-hc%d" % (NAME, i + 1): sys.exit("container name conflict")
            r = sh(*base, "--name", "%s-hc%d" % (NAME, i + 1), "--memory", C["hc_memory"], "--network", "container:" + NAME, IMAGE,
                   "./arma3server_x64", "-client", "-connect=127.0.0.1", "-port=%d" % port, "-password=" + password,
                   "-profiles=hcprofiles%d" % (i + 1), "-name=chrhc%d" % (i + 1), "-limitFPS=50", "-world=empty", "-mod=" + mods)
            if r.returncode: sys.exit("headless client: " + r.stderr.strip()[-300:])
    with step("watcher", timings), open(ROOT + "/watch.log", "a") as log:
        watcher = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_watch", run_dir], start_new_session=True,
                         stdout=log, stderr=subprocess.STDOUT)
    st["watcher"] = [watcher.pid, process_start(watcher.pid)]
    st["steps"] = timings
    write_state(st)
    print("seconds:", " ".join(f"{k}={v}" for k, v in timings.items()))
    print("up: %s, ready after %d s%s. Stops itself after %d min without a command. Run folder: %s"
          % (profile, st["boot_s"], ", %d headless client(s) starting" % hc if hc else "", idle, run_dir))
    for l in logs():
        if re.search(C["log_lines"], l): print("  " + l.strip())


@serialized
def down(why="asked", expected=None):
    if why == "doctor" and running(): return
    try: st = state()
    except ValueError:
        if running(): sys.exit("invalid bed.json on a running slot")
        st = None
    if expected and (not st or st["run"] != expected or idle_s(st) <= st["idle"] * 60): return
    names = members(NAME, containers())
    with step("report"):
        if st and running():
            try: report()
            except Exception as e: print("report not written:", e)
    cleanup(names)
    release(LOCK, SLOT)
    print("down (%s): stopped %s" % (why, ", ".join(names) or "nothing"))


def idle_s(st, root=None):
    root = root or ROOT
    if any(active for _, active in busy_files(root, clean=True)): return 0
    last = Path(root, "last")
    return time.time() - max(last.stat().st_mtime if last.exists() else 0, st["started"] + st.get("boot_s", 0))


def watch(expected):
    while True:
        time.sleep(30)
        st = state()
        if not st or st["run"] != expected or not running(): return
        if idle_s(st) > st["idle"] * 60:
            print(time.strftime("%F %T"), "idle for %d min: stopping" % st["idle"], flush=True)
            return down("idle", expected)


# ---------- running scripts

def strip_comments(s):
    """compile knows no comments. Cut // and /* */ outside strings."""
    out, i, q = [], 0, None
    while i < len(s):
        c = s[i]
        if q:
            out.append(c)
            if c == q:
                if s[i + 1:i + 2] == q: out.append(q); i += 1      # a doubled quote stays inside the string
                else: q = None
        elif c in "\"'": q = c; out.append(c)
        elif s.startswith("//", i):
            j = s.find("\n", i); i = len(s) if j < 0 else j; continue
        elif s.startswith("/*", i):
            j = s.find("*/", i + 2); i = len(s) if j < 0 else j + 2; continue
        else: out.append(c)
        i += 1
    return "".join(out)


def join_parts(lines, tok):
    """Log lines -> [(tag, text)] of this run, long values put together again, in the order they were sent."""
    parts, mark = {}, "CHRT@%s|" % tok
    for l in lines:
        if mark not in l: continue
        seq, i, n, tag, chunk = l[l.index(mark) + len(mark):].split("|", 4)
        parts.setdefault(int(seq), [tag, {}, int(n)])[1][int(i)] = chunk
    return [(tag, "".join(ch.get(i, "<part lost>") for i in range(n))) for _, (tag, ch, n) in sorted(parts.items())]


STAMP = re.compile(r"^\s*\d{1,2}:\d\d:\d\d ")


def parse_errors(lines):
    """Script errors in log lines -> [signature]: the message, then the file and line, or where in the script it stopped."""
    out, cur = [], None
    for l in lines + [""]:
        l = STAMP.sub("", l)
        if cur and "msg" in cur:               # the line after the message names the file, if a file is known
            out.append("%s @ %s" % (cur["msg"], l.strip()[5:] if l.startswith("File ") else cur["at"])); cur = None
        if l.startswith("Error in expression"): cur = dict(at="")
        elif cur and l.startswith("  Error position: <"): cur["at"] = l[19:].strip()[:50]
        elif cur and l.startswith("  Error "): cur["msg"] = l[8:].strip()
    return out


def known(profile):
    f = "%s/known_errors/%s.txt" % (HERE, profile)
    if not os.path.exists(f): return []
    with open(f) as lines: return [l.strip() for l in lines if l.strip() and not l.startswith("#")]


def split_new(errors, profile):
    k = known(profile); return [e for e in errors if not any(x in e for x in k)]


def run(code, timeout=600, label="script"):
    """Run SQF on the test server -> (rows [(tag, text)], result text or None, new script errors during the run)."""
    st = state()
    if not st or not running(): sys.exit("the test bed is not up: test/bed.py up <profile>")
    tok = "%d-%d" % (os.getpid(), time.time() * 1000 % 10**9); rid = "//ID " + tok
    body = (rid + "\n" + PRE.replace("TOK", tok) + strip_comments(code).replace("call CHRT_out", "call _chrtOut") + POST).encode()
    script = save_script(st["run"], code, label)
    if len(body) > SIZE:
        record(st, label, script, tok, time.time(), [], None, None, "too long")
        sys.exit("script too long for one command file; split it")
    boot = [l for l in logs("-t") if "CHRT|boot|" in l] or sys.exit("the test server has not booted (no CHRT|boot line)")
    boot_t = datetime.datetime.fromisoformat(boot[-1].split()[0][:26].rstrip("Z")).replace(tzinfo=datetime.timezone.utc).timestamp()
    busy = "%s/busy.%d" % (ROOT, os.getpid()); Path(busy).write_text(process_start(os.getpid()))
    try:
        t0 = time.time(); since = str(int(t0) - 1)
        with open(Q + "/.lock", "a+") as lock:   # two callers must not pick the same file
            fcntl.flock(lock, fcntl.LOCK_EX); lock.seek(0)
            n = max(int((time.time() - boot_t) / TICK) + 4, int(lock.read().strip() or 0) + 1)
            if n > FILES: sys.exit("command files used up: bed.py down, then up again")
            with open("%s/%d.sqf" % (Q, n), "r+b") as f: f.write(body.ljust(SIZE))
            lock.seek(0); lock.truncate(); lock.write(str(n)); lock.flush()
        while True:
            time.sleep(2)
            lines = logs("--since", since)
            a = next((i for i, l in enumerate(lines) if "CHRT|start|" in l and rid in l), None)
            b = next((i for i, l in enumerate(lines) if "CHRT|done|" in l and rid in l), None)
            if b is not None: outcome = "ok"
            elif not running(): outcome = "server stopped"
            elif time.time() - t0 > timeout: outcome = "timeout"
            else: continue
            data = record(st, label, script, tok, t0, lines, a, b, outcome)
            if outcome == "timeout":
                print("The script may still be running. Use down then up to stop it.", file=sys.stderr)
                sys.exit("timeout: no CHRT|done line after %d s (%s)" % (timeout, label))
            if outcome == "server stopped": sys.exit("the test server stopped during the run")
            return data
    finally:
        os.unlink(busy); open(ROOT + "/last", "w").close()


def clean_label(label):
    return re.sub(r"[^A-Za-z0-9._-]", "_", label)[:60]


def save_script(folder, code, label):
    scripts = Path(folder, "scripts")
    scripts.mkdir(exist_ok=True)
    with (scripts / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        n = max((int(p.name.split("-")[0]) for p in scripts.glob("*.sqf") if p.name.split("-")[0].isdigit()), default=0) + 1
        path = scripts / f"{n:03}-{clean_label(label)}.sqf"
        with path.open("x") as f: f.write(code)
        return "scripts/" + path.name


def parse_verdict(raw):
    try: value = json.loads(raw)
    except ValueError: value = None
    if (isinstance(value, list) and len(value) == 3 and isinstance(value[0], str)
            and isinstance(value[1], bool) and isinstance(value[2], str)):
        return tuple(value)
    return "malformed verdict", False, raw


def record(st, label, script, tok, t0, lines, a, b, outcome):
    segment = lines[a:b + 1 if b is not None else None] if a is not None else []
    rows = join_parts(segment, tok)
    fps = [float(v) for t, v in rows if t == "__fps"]; rows = [r for r in rows if r[0] != "__fps"]
    result = None
    if b is not None:
        done = lines[b].split("CHRT|done|", 1)[1]
        if done.endswith(',"nil"]'): outcome = "no result"
        else: result = done
    # Packaged scenarios already call verdict in Python and should avoid this tag.
    for tag, raw in rows:
        if tag == "verdict": verdict(*parse_verdict(raw))
    errors = parse_errors(segment); new = split_new(errors, st["profile"])
    rec = dict(script=script, outcome=outcome, started=a is not None, t=time.strftime("%T"), label=label, seconds=round(time.time() - t0), fps=fps, rows=len(rows), errors=errors, new=new, result=result)
    with open(st["run"] + "/commands.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
    with open(st["run"] + "/out.jsonl", "a") as f: f.write(json.dumps(dict(label=label, rows=rows)) + "\n")
    return rows, result, new


def cli_run(argv):
    src = argv[0]
    label = opt(argv, "--label", "stdin" if src == "-" else os.path.basename(src))
    args = argv[1:]
    if "--label" in args:
        i = args.index("--label")
        del args[i:i+2]
    timeout = int(args[0]) if args else 600
    code = sys.stdin.read() if src == "-" else Path(src).read_text()
    rows, result, new = run(code, timeout, label)
    for tag, text in rows: print("%s|%s" % (tag, text))
    for e in new: print("ERROR:", e, file=sys.stderr)
    if result is None:                         # a script that does not compile ends like this, silently
        print("the script returned nothing: it did not compile, or it ended without a value", file=sys.stderr); sys.exit(2)
    print("done|" + result)
    if any(tag == "verdict" and not parse_verdict(raw)[1] for tag, raw in rows): sys.exit(3)


# ---------- status, errors

def slots(work):
    for root in sorted(Path(work).glob("test*"), key=lambda p: (len(p.name), p.name)):
        suffix = root.name[4:]
        if root.is_symlink() or not root.is_dir(): continue
        if suffix and (suffix == "1" or not valid_slot(suffix)): continue
        yield suffix or "1", root, "chrtest" + suffix


def records(folder, file):
    path = Path(folder, file)
    if path.exists():
        with path.open() as f:
            for line in f:
                if line.strip(): yield json.loads(line)


def totals(folder):
    checks = [v for v in records(folder, "verdicts.jsonl") if not v.get("picture")]
    passed = sum(bool(v["ok"]) for v in checks)
    cmds = list(records(folder, "commands.jsonl"))
    last = {k: cmds[-1][k] for k in ("t", "label", "seconds")} if cmds else None
    return dict(passed=passed, failed=len(checks)-passed, commands=len(cmds),
                new_errors=sum(bool(c.get("new")) for c in cmds), last=last)


def slot_rows(work, active, memory):
    for slot, root, name in slots(work):
        st = read_json(root / "bed.json")
        row = dict(slot=slot, state="up" if name in active else "STOPPED" if st else "down",
                   memory=memory.get(name, "-"))
        if st:
            row.update(profile=st["profile"], minutes=int((time.time()-st["started"])/60),
                       idle=int(idle_s(st, root)/60), limit=st["idle"], **totals(st["run"]))
        yield row


def status_all(as_json):
    active = [n for n, s in containers().items() if s == "running" and re.fullmatch("chrtest[0-9]*", n)]
    memory = {}
    if active:
        stats = sh("docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}", *active)
        memory = dict(line.split(maxsplit=1) for line in stats.stdout.splitlines() if line)
    rows = list(slot_rows(WORK, active, memory))
    lock = read_json(LOCK)
    if as_json:
        for row in rows: row["live_holder"] = (lock or {}).get("slot")
        return print(json.dumps(rows))
    if lock: print(holder_message(lock))
    for row in rows:
        print("slot {slot} {state} {memory}".format(**row), end="")
        if "profile" in row:
            print(" {profile} {minutes} min idle {idle}/{limit} min | {passed} passed {failed} failed | "
                  "{new_errors} commands with new errors".format(**row), end="")
            if row["last"]: print(" | {t} {label} {seconds}s".format(**row["last"]), end="")
        print()


def report_all(work):
    import html
    runs = [(d.name, slot, d) for slot, root, _ in slots(work)
            for d in (root / "runs").glob("*") if d.is_dir() and not d.is_symlink()]
    page = ["<!doctype html><meta charset=utf-8><title>All runs</title><h1>All runs</h1>",
            "<table cellpadding=6><tr><th>Time<th>Slot<th>Profile<th>Passed<th>Commands<th>Commands with new errors</tr>"]
    for name, slot, folder in sorted(runs, reverse=True):
        path = folder / "report.html"
        if not path.exists(): report(str(folder))
        t = totals(folder)
        stamp, profile = (name[:15], name[16:]) if re.match(r"^\d{8}-\d{6}-", name) else (name, "?")
        page.append("<tr><td><a href='%s'>%s</a><td>%s<td>%s<td>%d of %d<td>%d<td>%d</tr>" %
                    (html.escape(str(path.relative_to(work))), html.escape(stamp), slot, html.escape(profile),
                     t["passed"], t["passed"]+t["failed"], t["commands"], t["new_errors"]))
    path = Path(work, "runs.html")
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text("\n".join(page + ["</table>"]))
    print("report:", path)


def findings(root, name, inventory, mounted):
    if (root / "bed.json").exists():
        try: st = read_json(root / "bed.json") or {}
        except ValueError: st = {}
        pid, start = st.get("watcher", (None, None))
        yield "bed.json, watcher " + ("running" if start and process_start(pid) == start else "missing")
    for n in members(name, inventory): yield n + " " + inventory[n]
    if str(root / "merged") in mounted: yield "overlay mounted"
    for path, active in busy_files(root):
        if not active: yield "stale " + path.name


def doctor(fix):
    inventory, mounted, lock = containers(), mounts(), read_json(LOCK)
    for slot, root, name in slots(WORK):
        issues = list(findings(root, name, inventory, mounted))
        if lock and slot == lock["slot"]: issues.append(holder_message(lock))
        for item in issues: print("slot", slot, item, flush=True)
        if fix and issues and inventory.get(name) not in ("running", "paused", "restarting"):
            rc = subprocess.call([sys.executable, __file__, "_cleanup"], env=dict(os.environ, CHR_BED_SLOT=slot))
            if rc: sys.exit(rc)


def status():
    lock = read_json(LOCK)
    if lock: print(holder_message(lock))
    st = state()
    if not st: return print("down")
    up_ = running()
    mem = sh("docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", NAME).stdout.strip() if up_ else "-"
    hcs = sum("connected (id=HC" in l for l in logs()) if up_ else 0
    print("%s: %s | up %d min | idle %d of %d min | memory %s | headless clients connected %d of %d | %s"
          % (st["profile"], "running" if up_ else "STOPPED (bed.py down to clear)", (time.time() - st["started"]) / 60,
             idle_s(st) / 60, st["idle"], mem, hcs, st["hc"], st["run"]))


def all_errors():
    """Every script error since the start -> ({signature: count}, [new signatures])."""
    st = state() or sys.exit("down")
    count = {}
    for e in parse_errors(logs()): count[e] = count.get(e, 0) + 1
    return count, split_new(sorted(count), st["profile"])


def errors():
    count, new = all_errors()
    for e, n in sorted(count.items(), key=lambda x: -x[1]): print("%4d  %s  %s" % (n, "NEW  " if e in new else "known", e))
    print("%d different script errors since the start, %d new" % (len(count), len(new)))


WARN = re.compile(r"requires addon|Missing addons|Cannot open|Cannot load|No entry '|Addon .* not found")


def warnings():
    """Load problems in the log (missing dependency, file or config entry), each once."""
    return sorted({STAMP.sub("", l).strip()[:200] for l in logs() if WARN.search(l)})


# ---------- packaged tests (test/scenarios)

def scen(name, args, timeout=600):
    rows, result, new = run("private _args = %s;\n" % json.dumps(args) + open("%s/scenarios/%s.sqf" % (HERE, name)).read(), timeout, name)
    if result is None: sys.exit("scenario %s did not run: %s" % (name, "; ".join(new) or "no result"))
    out = []
    for t, v in rows:
        try: out.append((t, json.loads(v)))
        except ValueError: out.append((t, v))
    return out, new


def verdict(name, ok, text, **more):
    st = state()
    with open(st["run"] + "/verdicts.jsonl", "a") as f: f.write(json.dumps(dict(t=time.strftime("%T"), name=name, ok=ok, text=text, **more)) + "\n")
    print("%s  %s: %s" % ("PASS" if ok else "FAIL", name, text), flush=True); return ok


def s_drive(a):
    """drive X1 Y1 X2 Y2 [--class C ...] [--limit S] [--one-way] [--hc] [--facing-away] [--behaviour CARELESS|SAFE|AWARE|COMBAT] [--passenger] [--max-off S]: tracked AI drives, both ways, car and truck. Behaviour AWARE unless given (a squad's driver; CARELESS keeps to roads best, COMBAT worst). Fails if it does not arrive or leaves the road for more than S seconds in one stretch (default 15; not judged in COMBAT)"""
    import math
    x1, y1, x2, y2 = map(float, a[:4])
    limit = int(opt(a, "--limit", 60 + math.hypot(x2 - x1, y2 - y1) / 3))
    legs = [("there", [x1, y1], [x2, y2])] + ([] if "--one-way" in a else [("back", [x2, y2], [x1, y1])])
    traces, good = [], True
    mode = opt(a, "--behaviour", "AWARE").upper(); max_off = int(opt(a, "--max-off", 15))
    for c in opt(a, "--class", many=True) or ["C_Offroad_01_F", "C_Truck_02_transport_F"]:
        for way, p, q in legs:
            d = dict(scen("drive", [p, q, c, limit, "--hc" in a, "--facing-away" in a, mode, "--passenger" in a], limit + (420 if "--hc" in a else 120))[0]); r, tr = d["drive"], d["trace"]
            off = sum(1 for t in tr if not t[5]); label = "%s %s%s" % (c, way, "" if mode == "AWARE" else " " + mode) + (" led by a passenger" if "--passenger" in a else ""); traces.append((label, tr))
            run_off = max((len(g) for g in "".join("x" if not t[5] else " " for t in tr).split()), default=0)
            text = "%s after %d s (%d m straight line), %d s more than 20 m from a road (longest stretch %d s), top speed %d km/h, damage %.2f, simulated on the %s" % (
                r[0], r[1], r[2], off, run_off, max([t[4] for t in tr] or [0]), max([t[6] for t in tr] or [0]), r[5])
            if len(r) > 8 and r[8] == "DoNotPlan" and not any(t[4] for t in tr): text += "; the driver never planned a route"
            if r[0] != "arrived":
                text += "; stopped at %s, %d m short; nearest things: %s; broken: %s" % (
                    r[4], r[3], ", ".join("%s %d m" % (n[1] or n[0], n[2]) for n in d.get("near", [])[:6]) or "none", ", ".join(d.get("hit", [])) or "nothing")
            good &= verdict("drive " + label, r[0] == "arrived" and (run_off <= max_off or mode == "COMBAT"), text, trace=tr)
    sys.path.insert(0, REPO + "/tools")
    try: import draw
    except ImportError:
        print("no picture: tools/draw.py is not here")
        return good
    st = state(); pic = "%s/drive-%s.png" % (st["run"], time.strftime("%H%M%S"))
    draw.drive(traces, pic, "%d,%d to %d,%d" % (x1, y1, x2, y2)); print("picture:", pic)
    with open(st["run"] + "/verdicts.jsonl", "a") as f: f.write(json.dumps(dict(t=time.strftime("%T"), name="drive picture", ok=True, text="", picture=pic)) + "\n")
    return good


def s_site(a):
    """site MARKER ...: a stand-in rebel walks up to each site (campaign running); what spawned, and is anyone stuck"""
    rows, _ = scen("site", list(a), 300); good = True
    if rows and rows[0][0] == "nocampaign": sys.exit("no campaign is running: test/bed.py up live, then scenario campaign")
    for _, (m, side, saved, units, veh, flags, floating, under, pos) in rows:
        text = "held by %s, %d in its garrison list, %d soldiers and %d vehicles there, %d flag(s), at %s" % (side, saved, units, veh, flags, pos[:2])
        if floating: text += "; in the air: %s" % floating
        if under: text += "; under the ground: %s" % under
        good &= verdict("site " + m, not floating and not under and (units > 0 or saved == 0), text)
    return good


def s_campaign(a=()):
    """campaign: (live profile) load the copy of the live save; towns, support, money and headless clients against the save"""
    st = state(); t0 = time.time()
    rows, _ = scen("campaign_start", [], 900)
    if rows[0][1] not in ("loading", "already running"): return verdict("campaign", False, rows[0][1])
    check = dict(scen("campaign_check", [900, st["hc"]], 1300)[0])
    r = check["campaign"]
    if r == "not loaded": return verdict("campaign", False, "the campaign did not finish loading in 15 minutes")
    towns, saved, bad, markers, unknown, money, saved_money, hcs, fps, units, veh = r
    if rows[0][1] == "loading": st["load_s"] = round(time.time() - t0)     # a second check must not count as a load
    st["fps"] = fps; write_state(st)
    count, new = all_errors()
    added = check["campaign_towns"]
    ok = towns == saved + len(added) and not bad and hcs >= st["hc"] and not new
    verdict("campaign", ok, "loaded in %s s; towns %d (save %d), new to the save: %s; towns whose support differs from the save: %d %s; sites %d, new to the save: %s; "
            "rebel money %s (save %s); headless clients %d of %d; %d units, %d vehicles, %d frames/s; script errors: %d different, %d new"
            % (st.get("load_s", "?"), towns, saved, added or "none", len(bad), bad[:5] or "", markers, unknown or "none", money, saved_money, hcs, st["hc"], units, veh, fps, len(count), len(new)))
    if ok and not st.get("modified") and not st.get("added") and "load_s" in st:   # what later mod checks are compared with
        json.dump(dict(mods=st["mods"], boot_s=st["boot_s"], load_s=st["load_s"], fps=fps, errors=sorted(count), warnings=warnings(), when=time.strftime("%F %T")),
                  open(ROOT + "/baseline-live.json", "w"))
    return ok


def s_soak(a):
    """soak MINUTES: frame rate, unit count and memory every 30 s"""
    end = time.time() + 60 * int(a[0] if a else 10); rows = []
    while True:
        r = scen("sample", [], 120)[0][0][1]
        rows.append(r + [sh("docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", NAME).stdout.split("/")[0].strip()])
        if time.time() > end: break
        time.sleep(30)
    return verdict("soak", True, "%d samples over %s min: frames/s average %.1f, lowest %.1f; units %d to %d; memory %s to %s" % (
        len(rows), a[0] if a else 10, sum(r[0] for r in rows) / len(rows), min(r[0] for r in rows), rows[0][2], rows[-1][2], rows[0][5], rows[-1][5]), samples=rows)


def s_roads(a=()):
    """roads: (map profile) this mod's roads: ground, loose ends, trees, things standing in the roadway (north.py check)"""
    if not C["roads"]: sys.exit("no roads check command is set")
    check = sh(*C["roads"])
    if check.returncode: sys.exit("roads check failed: " + check.stderr[-400:])
    out = check.stdout
    rows = [json.loads(l[5:]) for l in out.split("\n") if l.startswith("road|")]
    bad = [r[0] for r in rows if r[2] or r[5] or r[6] or r[7]]
    return verdict("roads", bool(rows) and not bad, "%d points on %d roads, worst height error %.2f m; roads with a fault: %s" % (
        sum(r[1] for r in rows), len(rows), max([r[3] for r in rows] or [0]), ", ".join(bad) or "none"), rows=rows)


def s_routes(a):
    """routes X1 Y1 X2 Y2 [X3 Y3 ...] [--behaviour B ...] [--max-off M]: the route the game plans for a car between every two of the places, each way, without driving: metres off the road. Fails on a stretch off the road longer than M (default 60) for SAFE or AWARE"""
    nums = []
    for v in a:
        if v.startswith("--"): break
        nums.append(float(v))
    places = list(zip(nums[0::2], nums[1::2])); modes = [m.upper() for m in opt(a, "--behaviour", many=True)] or ["SAFE", "AWARE", "COMBAT"]
    limit = float(opt(a, "--max-off", 60)); good, by = True, {}
    legs = [[list(p), list(q)] for p in places for q in places if p != q]
    rows, _ = scen("routes", [legs, modes], 60 + 20 * len(legs) * len(modes))
    for _, (p, q, mode, length, off, worst, thin) in rows:
        ok = bool(thin) and (worst <= limit or mode not in ("SAFE", "AWARE"))
        text = "%d m, %d m more than 20 m from a road, longest stretch %d m" % (length, off, worst) if thin else "the game found no route"
        good &= verdict("route %d,%d to %d,%d %s" % (*p, *q, mode), ok, text)
        by.setdefault(mode, []).append(("%d,%d>%d,%d" % (*p, *q), [[0, x, y, 0, 0, on, 0] for x, y, on in thin]))
    sys.path.insert(0, REPO + "/tools")
    try: import draw
    except ImportError:
        print("no picture: tools/draw.py is not here")
        return good
    st = state()
    for mode, traces in by.items():
        pic = "%s/routes-%s-%s.png" % (st["run"], mode, time.strftime("%H%M%S")); draw.drive(traces, pic, "planned routes, " + mode); print("picture:", pic)
        with open(st["run"] + "/verdicts.jsonl", "a") as f: f.write(json.dumps(dict(t=time.strftime("%T"), name="routes picture " + mode, ok=True, text="", picture=pic)) + "\n")
    return good


SCENARIOS = dict(drive=s_drive, site=s_site, campaign=s_campaign, soak=s_soak, roads=s_roads, routes=s_routes)


@serialized
def fetch(ids):
    """Download Workshop items into the test copy only, with the server's own SteamCMD and its saved login."""
    if members(NAME, containers()): sys.exit("bed.py down first")
    with step("fetch mount"): mount()
    try:
        with step("fetch"):
            env = sh("docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", LIVE).stdout   # never printed: it holds secrets
            user = next((l[11:] for l in env.split("\n") if l.startswith("STEAM_USER=")), "") or sys.exit("no STEAM_USER on the live server")
            r = subprocess.run(["docker", "run", "--rm", "--user", USER, "--tmpfs", "/tmp:rw,exec,size=100M", "--cpuset-cpus", CORES, "-e", "STEAM_USER",
                                *environment(C["env"] + C["fetch_env"]),
                                "-v", M + ":/home/container", "-w", "/opt/arma3", "--entrypoint", C["entrypoint"], IMAGE, "/usr/bin/python3", "-c",
                                "import workshop; workshop.download(%r); [workshop.lowercase_dir(workshop.ARMA_DIR + '/' + workshop.WORKSHOP + m) for m in %r]" % (list(ids), list(ids))],
                               env=dict(os.environ, STEAM_USER=user))
    finally:
        unmount()
    sys.exit(r.returncode)


def modcheck(workshop, localmod, hc=0):
    """A mod before it goes live: the live copy without it (kept as the baseline) and with it, compared."""
    if running(): sys.exit("bed.py down first: the mod check starts its own test servers")
    live = sh("docker", "top", LIVE, "-o", "pid,args").stdout
    base_f = ROOT + "/baseline-live.json"; base = json.load(open(base_f)) if os.path.exists(base_f) else {}
    if not base or '-mod="%s"' % base["mods"] not in live and "-mod=%s " % base["mods"] not in live:
        print("no baseline for the live server's present mod list: taking one first"); up("live", hc=hc)
        ok = s_campaign(); down("baseline")
        if not ok: sys.exit("the live copy does not pass without the mod: fix that first")
        base = json.load(open(base_f))
    up("live", workshop=workshop, localmod=localmod, hc=hc)
    ok = s_campaign(); st = state(); count, _ = all_errors()
    new_e = split_new([e for e in count if e not in base["errors"]], "live"); new_w = [w for w in warnings() if w not in base["warnings"]]
    missing = [w for w in new_w if re.search("requires addon|Missing addons", w)]
    fps = st.get("fps", 0)
    good = verdict("modcheck", not new_e and not missing and "load_s" in st and fps >= 0.8 * base["fps"],
                   "%s. New script errors: %d. Missing dependencies: %d. Other new load warnings: %d. Start %d s (was %d), campaign load %s s (was %d), %s frames/s (was %s)."
                   % ("OK to add" if not new_e and not missing and "load_s" in st and fps >= 0.8 * base["fps"] else "DO NOT ADD as it is",
                      len(new_e), len(missing), len(new_w) - len(missing), st["boot_s"], base["boot_s"], st.get("load_s", "none"), base["load_s"], fps, base["fps"]),
                   errors=new_e, warnings=new_w[:40], added=st["added"])
    for e in new_e[:20]: print("  error:", e)
    for w in new_w[:20]: print("  warning:", w)
    down("mod check done"); return good


# ---------- the report page

def report(run_dir=None):
    """report.html in the run folder (one file, pictures inside) and the list of all runs."""
    import base64, html
    st = state(); run_dir = run_dir or (st or sys.exit("down: bed.py report <run folder>"))["run"]
    read = lambda f: list(records(run_dir, f))
    ver, cmds = read("verdicts.jsonl"), read("commands.jsonl"); e = html.escape
    live_now = st and st["run"] == run_dir and running()
    count, new = all_errors() if live_now else ({}, [])
    if live_now: json.dump(dict(st, errors=count, new=new, warnings=warnings()), open(run_dir + "/summary.json", "w"))
    sm = json.load(open(run_dir + "/summary.json")) if os.path.exists(run_dir + "/summary.json") else {}
    checks = [v for v in ver if not v.get("picture")]; fails = sum(1 for v in checks if not v["ok"])
    h = ["<!DOCTYPE html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Test run %s</title>" % e(os.path.basename(run_dir)),
         "<meta name='claude:search' content='Report of one run of a private Arma 3 test server. It lists the checks that passed or failed, speed numbers, "
         "script errors and the commands run, with pictures of the paths test vehicles took. A dark single page of tables; a test log.'>",
         "<style>body{font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:2em auto;padding:0 1em;background:#16181c;color:#e6e6e6}"
         "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #333;padding:.35em .6em;text-align:left;vertical-align:top}"
         ".ok{color:#5fd38a}.no{color:#ff6b5e}img{max-width:100%;border:1px solid #333}code{color:#c9d1d9}h2{margin-top:1.6em}</style>",
         "<h1>Test run %s</h1>" % e(os.path.basename(run_dir)),
         "<p>Private test server, profile <b>%s</b>%s. <b class=%s>%d of %d checks passed.</b> Nothing here was seen in a game: the pictures are drawn from the server's data.</p>"
         % (e(sm.get("profile", "?")), e(", extra mods " + sm["added"].strip(";")) if sm.get("added") else "", "no" if fails else "ok", len(checks) - fails, len(checks)),
         "<h2>Speed</h2><table><tr><th>Server start<th>Campaign load<th>Frames per second<th>Headless clients asked for</tr><tr><td>%s s<td>%s<td>%s<td>%s</tr></table>"
         % (sm.get("boot_s", "?"), "%s s" % sm["load_s"] if "load_s" in sm else "none loaded", sm.get("fps", "see commands"), sm.get("hc", 0)),
         "<h2>Checks</h2><table><tr><th>Time<th>Check<th>Result<th>What was found</tr>"]
    for v in ver:
        if v.get("picture"): continue
        h.append("<tr><td>%s<td>%s<td class=%s>%s<td>%s</tr>" % (v["t"], e(v["name"]), "ok" if v["ok"] else "no", "pass" if v["ok"] else "FAIL", e(v["text"])))
    h.append("</table>")
    for v in ver:
        if v.get("picture") and os.path.exists(v["picture"]):
            h.append("<h2>Picture, %s</h2><img alt='paths the test vehicles took' src='data:image/png;base64,%s'>" % (v["t"], base64.b64encode(open(v["picture"], "rb").read()).decode()))
    errs = sm.get("errors", {})
    h.append("<h2>Script errors</h2><p>%d different since the start, <b class=%s>%d new</b> (not on the known list of this profile).</p><table><tr><th>Count<th><th>Error</tr>" % (
        len(errs), "no" if sm.get("new") else "ok", len(sm.get("new", []))))
    for x, n in sorted(errs.items(), key=lambda i: (i[0] not in sm.get("new", []), -i[1])):
        h.append("<tr><td>%d<td class=%s>%s<td><code>%s</code></tr>" % (n, "no" if x in sm["new"] else "", "new" if x in sm["new"] else "known", e(x)))
    h.append("</table><h2>Commands</h2><table><tr><th>Time<th>Script<th>Outcome<th>Seconds<th>Frames/s before, after<th>Rows<th>New errors</tr>")
    for c in cmds:
        label = e(c["label"])
        if c.get("script"): label = "<a style='color:lightblue' href='%s'>%s</a>" % (e(c["script"]), label)
        outcome = c.get("outcome", "ok" if c.get("result") is not None else "no result")
        h.append("<tr><td>%s<td>%s<td class=%s>%s<td>%s<td>%s<td>%s<td class=%s>%d</tr>" % (
            c["t"], label, "ok" if outcome == "ok" else "no", e(outcome), c["seconds"], ", ".join("%.0f" % f for f in c["fps"]), c["rows"], "no" if c["new"] else "", len(c["new"])))
    h.append("</table><p>Full output of every command: <code>out.jsonl</code> in <code>%s</code>.</p></html>" % e(run_dir))
    open(run_dir + "/report.html", "w").write("\n".join(h))
    rows = []
    runs = os.path.dirname(os.path.abspath(run_dir))
    for d in sorted(os.listdir(runs), reverse=True):
        f = os.path.join(runs, d, "verdicts.jsonl")
        v = [x for x in (json.loads(l) for l in open(f)) if not x.get("picture")] if os.path.exists(f) else []
        if os.path.exists(os.path.join(runs, d, "report.html")):
            rows.append("<tr><td><a href='%s/report.html'>%s</a><td>%d of %d checks passed</tr>" % (d, d, sum(1 for x in v if x["ok"]), len(v)))
    open(runs + "/index.html", "w").write("<!DOCTYPE html><meta charset=utf-8><title>Test runs</title><table>%s</table>" % "".join(rows))
    print("report:", run_dir + "/report.html"); return run_dir + "/report.html"


# ---------- self-test (no server)

def selftest():
    assert strip_comments('a = "x // y"; // c\nb = \'/* z */\'; /* d\n e */ c') == 'a = "x // y"; \nb = \'/* z */\';  c'
    assert strip_comments('s = "a ""b"" // c"; t // d') == 's = "a ""b"" // c"; t '
    lines = [" 8:00:01 CHRT@7|2|1|2|trace|cd", " 8:00:01 CHRT@7|1|0|1|a|x|y", " 8:00:01 CHRT@7|2|0|2|trace|ab", "CHRT@8|1|0|1|other|z"]
    assert join_parts(lines, "7") == [("a", "x|y"), ("trace", "abcd")]
    log = [" 8:14:22 Error in expression <ll flagX}) then {", "private _x = 1;", " 8:14:22   Error position: <flagX;", "more>",
           " 8:14:22   Error Undefined variable in expression: flagx", " 8:14:22 File x\\nimitz\\fn_flag.sqf..., line 12", " 8:14:23 something else",
           " 8:14:24 Error in expression <private _a = [1, 2;", "x>", " 8:14:24   Error position: <;", "x>", " 8:14:24   Error Missing ]", " 8:14:25 next"]
    e = parse_errors(log)
    assert e == ["Undefined variable in expression: flagx @ x\\nimitz\\fn_flag.sqf..., line 12", "Missing ] @ ;"], e
    assert [x for x in e if not any(k in x for k in ["fn_flag.sqf"])] == [e[1]]
    global ROOT, STATE
    with tempfile.TemporaryDirectory() as t:     # the report writer, on a made-up run
        ROOT, STATE = t, t + "/bed.json"; os.makedirs(t + "/runs/r1")
        open(t + "/runs/r1/verdicts.jsonl", "w").write(json.dumps(dict(t="1", name="drive <x>", ok=False, text="disabled & stuck")) + "\n")
        json.dump(dict(profile="map", boot_s=36, errors={"Missing ] @ ;": 2}, new=["Missing ] @ ;"]), open(t + "/runs/r1/summary.json", "w"))
        page = open(report(t + "/runs/r1")).read()
        assert "0 of 1 checks passed" in page and "drive &lt;x&gt;" in page and "disabled &amp; stuck" in page and ">new<" in page
        assert "r1/report.html" in open(t + "/runs/index.html").read()
    assert all(valid_slot(x) for x in ("1", "7", "123"))
    assert not any(valid_slot(x) for x in ("", "0", "01", "-1", "2a", "../x", "1.0"))
    assert settings(tomllib.loads("port=1234"))["port"] == 1234
    try: settings({"porrt": 1})
    except SystemExit as exc: assert "porrt" in str(exc)
    else: raise AssertionError("accepted unknown key")
    assert clean_label("../x y") == ".._x_y" and len(clean_label("x"*90)) == 60
    assert parse_verdict('["a",true,"b"]') == ("a", True, "b")
    assert parse_verdict('["a",false,"b"]') == ("a", False, "b")
    assert parse_verdict('["a","false","b"]')[0] == "malformed verdict"
    with tempfile.TemporaryDirectory() as t:
        root = Path(t, "test")
        root.mkdir()
        path = Path(t, "live.lock")
        acquire(path, lambda n: False, "1", "chrtest")
        try: acquire(path, lambda n: True, "2", "chrtest2")
        except SystemExit as exc: assert "slot 1" in str(exc)
        else: raise AssertionError("lock stolen")
        release(path, "2")
        assert path.exists()
        path.write_text(json.dumps(dict(slot="1", container="chrtest", since="1")))
        acquire(path, lambda n: False, "2", "chrtest2")
        release(path, "2")
        assert not path.exists()
        with step("example", root=root): pass
        start, end = (root / "steps.log").read_text().splitlines()
        assert "start example" in start and "end example" in end
        busy = root / f"busy.{os.getpid()}"
        busy.write_text("wrong start")
        issues = list(findings(root, "chrtest", {"chrtest-hc1": "exited"}, {str(root / "merged")}))
        assert len(issues) == 3 and any("stale" in x for x in issues)
        assert list(busy_files(root, True)) == [(busy, False)] and not busy.exists()
        for suffix in ("", "7"):
            folder = Path(t, "test" + suffix, "runs", "20260501-001122-map")
            folder.mkdir(parents=True)
            st = dict(run=str(folder), profile="map", started=time.time(), idle=20)
            script = save_script(folder, "true", "sample")
            record(st, "sample", script, "7", time.time(), ["CHRT@7|1|0|1|x|y"], 0, None, "timeout")
            assert next(records(folder, "commands.jsonl"))["rows"] == 1
            if not suffix: (root / "bed.json").write_text(json.dumps(st))
        rows = list(slot_rows(t, ["chrtest"], {}))
        assert [r["state"] for r in rows] == ["up", "down"]
        STATE = t + "/unused"
        report_all(t)
        page = Path(t, "runs.html").read_text()
        for suffix in ("", "7"):
            assert "test" + suffix + "/runs/" in page
        page = (folder / "report.html").read_text()
        assert "timeout" in page and "scripts/001-sample.sqf" in page
    print("selftest ok")


def opt(a, name, default=None, many=False):
    if name not in a: return [] if many else default
    vals = []
    for v in a[a.index(name) + 1:]:
        if v.startswith("--"): break
        vals.append(v)
    if not vals and not many: sys.exit("missing value for " + name)
    return vals if many else vals[0]


if __name__ == "__main__":
    a = sys.argv[1:]; cmd = a[0] if a else ""
    if cmd == "up" and "--mod" in a and "--no-mod" in a: sys.exit("choose --mod or --no-mod")
    if cmd == "up" and len(a) > 1:
        up(a[1], "none" if "--no-mod" in a else opt(a, "--mod"), opt(a, "--bridge"), opt(a, "--workshop", many=True), int(opt(a, "--hc", 0)), int(opt(a, "--idle", 20)), opt(a, "--localmod", many=True))
    elif cmd == "run" and len(a) > 1: cli_run(a[1:])
    elif cmd == "scenario" and len(a) > 1 and a[1] in SCENARIOS: sys.exit(0 if SCENARIOS[a[1]](a[2:]) else 1)
    elif cmd == "scenario": print("\n".join("  " + f.__doc__ + (" (not set up)" if f == s_roads and not C["roads"] else "") for f in SCENARIOS.values()))
    elif cmd == "modcheck": sys.exit(0 if modcheck(opt(a, "--workshop", many=True), opt(a, "--localmod", many=True), int(opt(a, "--hc", 0))) else 1)
    elif cmd == "fetch" and len(a) > 1: fetch(a[1:])
    elif cmd == "doctor": doctor("--fix" in a)
    elif cmd == "_cleanup": down("doctor")
    elif cmd == "status" and "--all" in a: status_all("--json" in a)
    elif cmd == "report" and "--all" in a: report_all(WORK)
    elif cmd == "status": status()
    elif cmd == "errors": errors()
    elif cmd == "report": report(a[1] if len(a) > 1 else None)
    elif cmd == "down": down()
    elif cmd == "_watch": watch(a[1])
    elif cmd == "selftest": selftest()
    else: sys.exit(__doc__)
