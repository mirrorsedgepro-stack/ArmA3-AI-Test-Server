#!/usr/bin/env python3
"""The private test bed: one command for every test setup of the Arma server. Never the live one.

  bed.py up <profile> [--mod DIR | --no-mod] [--bridge PBO] [--workshop ID ...] [--localmod DIR ...] [--servermod DIR ...]
            [--hc N] [--idle MIN] [--ready-when TEXT ...] [--ready-var NAME] [--ready-timeout S]
            [--preinit FILE | --preinit-all FILE] [--clear-var NAME ...] [--clear-prefix PREFIX ...]
  bed.py run <file.sqf | -> [timeout s] [--label NAME] [--hc N] [--follow] [--out FILE] [--no-stop | --stop-on-error]
            [--json VALUE | -- ARG ...]  run a script, print what it reports ([tag, data] call CHRT_out); ARGs arrive as _this
  bed.py lint FILE ... [--compile]       rough check of scripts without a game; --compile asks the running test server
  bed.py log PATTERN [--hc N] [--tail N] this slot's server (or headless client) log lines that match
  bed.py gm ACTION [ARG ...]             send a command to the bridge of the live copy
  bed.py scenario <name> [args] [--follow]   a packaged test from test/scenarios (bed.py scenario lists them)
  bed.py verdicts [run folder] [--name START] [--failed] [--json | --markdown]   the results of a run as a table
  bed.py survey X Y HALF [--grid M] [--objects] [--roads] --json FILE    the server's ground in a window
  bed.py scan CLASS ... [--grid M] --out DIR     floor plans of object classes
  bed.py modcheck [--workshop ID ...] [--localmod DIR ...] [--hc N]    is a mod safe to add? (starts and stops its own servers)
  bed.py modcheck --classes FILE [--profile NAME]    do these classes and models exist?
  bed.py fetch ID ...                    download Workshop items into the test copy only
  bed.py status [--all [--json]] | errors | report [run folder | --all] | down | doctor [--fix] | selftest

Profiles:
  map        plain test mission (test/mission), map mods only; the mod is built from this checkout
  antistasi  Antistasi Ultimate's own mission before a campaign starts (markers, route list)
  live       the live server's mod list and bridge with a fresh copy of the live save, no network
  inspect    test/inspect, joinable from the LAN and Tailscale (for a person with a game client)

It stops itself after --idle minutes (default 20) without a command. docs/TESTBED.md has the rest.
"""
import shutil, datetime, json, os, re, secrets, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
import tomllib
sys.path.insert(0, REPO + "/bridge")
import a3gm                                        # its sqf() and arg(): Python values and command-line words as SQF

DEFAULTS = dict(
    live="", volume="/var/lib/pterodactyl/volumes/{live}", work="~/chr-work", prefix="chrtest",
    image="pterodactyl-arma3-antistasi-arm64:1", cores="0-4,10-14", uid=988, gid=988, group="docker",
    entrypoint="FEX", env=["FEX_ROOTFS=/opt/x86-rootfs"], memory="24g", hc_memory="12g",
    port=2402, live_port=2412, workshop="steamapps/workshop/content/107410",
    base_mods=["583496184", "1128256978"], mod_folder="@chr_continued", mission="chrtest.chernarusredux",
    inspect_mission="chr_inspect.chernarusredux", bridge="servermods/@a3gm", framework="servermods/@a3kf",
    live_config="configs/main.cfg", basic="configs/basic.cfg", profiles_path="configs/profiles",
    live_name="antistasi_server", build=[], roads=[], roads_plan="", ready_when=[], storage="overlay",
    log_lines=r"chr_continued\|north\|ground|antistasi markers|A3GM\|installed|chr_continued\|antistasi\|places",
    profiles={
        "map": dict(cfg="chrtest_server.cfg", ids=[], queue_mod=False),
        "antistasi": dict(cfg="chrant_server.cfg", ids=["450814997", "3020755032"], queue_mod=True),
        "inspect": dict(cfg="chrinspect_server.cfg", ids=["450814997"], queue_mod=True),
        "live": dict(cfg="test_main.cfg", ids=[], queue_mod=True),
    })


def settings(data, defaults=DEFAULTS, prefix=""):
    result = defaults.copy()
    for key, value in data.items():
        if key not in defaults: sys.exit("unknown setting: " + prefix + key)
        if type(value) is not type(defaults[key]) or (isinstance(value, list) and not all(isinstance(x, str) for x in value)):
            sys.exit("wrong type for " + prefix + key)
        if key == "storage" and value not in ("overlay", "bind"): sys.exit("storage: overlay or bind")
        if key in ("port", "live_port") and not 1 <= value <= 65532: sys.exit("invalid port: " + key)
        if key in ("cfg", "mission", "inspect_mission", "mod_folder", "prefix") and not re.fullmatch(r"[\w@-][\w@.-]*", value):
            sys.exit("invalid name for " + prefix + key)
        if key in ("bridge", "framework", "basic", "live_config", "workshop", "profiles_path"):
            if not value or value.startswith("/") or ".." in value.split("/"): sys.exit("invalid path for " + key)
        result[key] = settings(value, defaults[key], prefix + key + ".") if isinstance(value, dict) else value
    return result


def config():
    path = os.environ.get("CHR_BED_CONFIG", HERE + "/bed.toml")
    if not os.path.exists(path) and "CHR_BED_CONFIG" not in os.environ: return DEFAULTS
    try:
        with open(path, "rb") as f: return settings(tomllib.load(f))
    except (OSError, tomllib.TOMLDecodeError) as e: sys.exit(str(e))


C = config()
LIVE = os.environ.get("CHR_BED_LIVE", C["live"]) or sys.exit("set CHR_BED_LIVE or live in bed.toml")
if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", LIVE): sys.exit("invalid live container name")
VOL = os.path.abspath(os.path.expanduser(C["volume"].replace("{live}", LIVE)))
UID, GROUP = str(C["uid"]), C["group"]
USER = "%s:%s" % (UID, C["gid"])
OWNER = UID + ":" + GROUP
RUNTIME = ["-e", "HOME=/home/container"] + [arg for var in C["env"] for arg in ("-e", var)]
RUNTIME += ["--entrypoint", C["entrypoint"]]
PROFILES = C["profiles"]


def valid_slot(value):
    return re.fullmatch("[1-9][0-9]*", value) is not None


SLOT = os.environ.get("CHR_BED_SLOT", "1")
if not valid_slot(SLOT): sys.exit("CHR_BED_SLOT must be a positive integer without leading zeros")
_S = "" if SLOT == "1" else SLOT
ROOT = os.path.join(os.path.realpath(os.path.expanduser(C["work"])), "test" + _S)
BIND = C["storage"] == "bind"; M = ROOT + ("/plain" if BIND else "/merged"); SPOOL = ROOT + "/gm_spool"
Q = M + "/chrtest/q"; STATE = ROOT + "/bed.json"
NAME = C["prefix"] + _S; IMAGE = C["image"]
if os.path.commonpath([os.path.realpath(VOL), os.path.realpath(ROOT)]) in (os.path.realpath(VOL), os.path.realpath(ROOT)):
    sys.exit("test and live folders must be separate")
CORES = C["cores"]
W = C["workshop"]
SIZE, FILES, TICK = 262144, 20000, 2             # command queue, must match test/mission/init.sqf
# diag_log cuts a line at about 1,000 characters: long values go out in numbered parts and are joined here
PRE = '''private _chrtOut = {
	params ["_t", ["_v", "<nil>"]];
	private _s = if (_v isEqualType "") then { _v } else { str _v };
	isNil {
		CHRT_seq = (missionNamespace getVariable ["CHRT_seq", 0]) + 1;
		private _n = (ceil ((count _s) / 800)) max 1;
		for "_i" from 0 to _n - 1 do { diag_log text format ["CHRT@TOK|%1|%2|%3|%4|%5", CHRT_seq, _i, _n, _t, _s select [_i * 800, 800]] };
	};
};
["__fps", diag_fps] call _chrtOut;
private _chrtR = ARGSQF call {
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


def live_line():
    """The live server's command line: from its process, or from its log while it is stopped. Read only."""
    top = [l for l in sh("docker", "top", LIVE, "-o", "pid,args").stdout.split("\n") if "arma3server_x64" in l and "-client" not in l]
    if top: return top[0]
    old = [l for l in logs(name=LIVE) if "arma3server_x64" in l and "-mod=" in l and "-client" not in l]
    if not old: sys.exit("no mod list: the live server is not running and its log has no start line")
    print("the live server is not running: using the mod list of its last start")
    return old[-1]


def mod_list(line, option):
    """The value of -mod or -serverMod on a command line, with or without quotes."""
    m = re.search(r'(?:^|\s)-%s="?([^"\s]*)' % option, line, re.I)
    return m[1].strip(";") if m else ""


def mod_args(mods, first="", server=()):
    """-> (the server's mod options, a headless client's). first: only on the server, before all others."""
    args = ["-mod=" + ";".join(x for x in (first, mods) if x)]
    return args + (["-serverMod=" + ";".join(server)] if server else []), ["-mod=" + mods]


def running(name=NAME):
    return sh("docker", "inspect", "-f", "{{.State.Running}}", name).stdout.strip() == "true"


def logs(*args, name=NAME):
    r = sh("docker", "logs", *args, name)
    return (r.stdout + r.stderr).replace("\r", "").split("\n")


def state():
    return json.load(open(STATE)) if os.path.exists(STATE) else None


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

WORK = os.path.dirname(ROOT)
LOCK = WORK + "/live.lock"


def step(action, fn, root=None):
    root = root or ROOT
    os.makedirs(root, exist_ok=True)
    def log(msg):
        with open(root + "/steps.log", "a") as f:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), action, msg, file=f)
            f.flush(); os.fsync(f.fileno())
    log("start")
    try: result = fn()
    except BaseException as exc:
        log("end failed " + type(exc).__name__)
        raise
    log("end ok")
    return result


def process_start(pid):
    try:
        with open("/proc/%s/stat" % pid) as f: return f.read().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError): return None


def alive(path):
    pid = os.path.basename(path).split(".")[-1]
    if not pid.isdecimal(): return False
    try:
        with open(path) as f: saved = f.read().strip()
    except OSError: return False
    return bool(saved and saved == process_start(pid))


def marker(kind):
    pid = os.getpid()
    path = "%s/%s.%d" % (ROOT, kind, pid)
    tmp = ROOT + "/.marker.%d" % pid
    with open(tmp, "w") as f: f.write(process_start(pid) or sys.exit("cannot read process start time"))
    os.replace(tmp, path)
    return path


def read_json(path):
    try:
        with open(path) as f: return json.load(f)
    except FileNotFoundError: return None


def take_live(path, active):
    # Callers serialise lock replacement. The starter PID protects the gap before docker run.
    while True:
        try: fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            h = read_json(path)
            if h is None: continue
            pid = h.get("pid")
            if (pid and h.get("start") and process_start(pid) == h["start"]) or active(h["container"]):
                sys.exit("live held by slot {slot} since {since} (CHR_BED_SLOT={slot} test/bed.py down frees it)".format(**h))
            print("taking over stale live lock from slot", h["slot"])
            os.unlink(path)
            continue
        with os.fdopen(fd, "w") as f:
            json.dump(dict(slot=SLOT, container=NAME, since=time.strftime("%H:%M"),
                           pid=os.getpid(), start=process_start(os.getpid())), f)
        return


def release_live(path, slot):
    if (read_json(path) or {}).get("slot") == slot: os.unlink(path)


def locked(path, fn, *args):
    import fcntl
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        return fn(*args)


def containers():
    r = sh("docker", "ps", "-a", "--format", "{{.Names}} {{.State}}")
    if r.returncode: sys.exit("cannot list containers: " + r.stderr.strip())
    return dict(line.split() for line in r.stdout.splitlines())


def owned(name, items):
    return [n for n in items if n == name or re.fullmatch(re.escape(name) + r"-hc[0-9]+", n)]


def mounted():
    with open("/proc/mounts") as f:
        return {re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[1]) for line in f}


def clear_containers():
    names = owned(NAME, containers())
    if LIVE in names: sys.exit("test name overlaps live server")
    for n in names:
        step("remove " + n, lambda: sh("docker", "rm", "-f", n, check=True))
    def verify():
        if owned(NAME, containers()): sys.exit("containers still present, retry down")
    step("verify containers gone", verify)
    return names


def unmount():
    if M not in mounted() and not os.path.ismount(M): return
    def checked():
        if owned(NAME, containers()): sys.exit("containers remain, retry down")
        r = sh("sudo", "-n", "umount", M)
        if r.returncode or M in mounted(): sys.exit("unmount failed: %s. Retry bed.py down." % r.stderr.strip())
    step("unmount", checked)


def findings(root, name, items, mounts):
    files = os.listdir(root)
    return dict(state="bed.json" in files, containers={n: items[n] for n in owned(name, items)},
                mounted=root + "/merged" in mounts,
                stale=[f for f in files if f.startswith("busy.") and not alive(root + "/" + f)],
                watcher=any(alive(root + "/" + f) for f in files if f.startswith("watcher.")))


def doctor(fix):
    items, mounts = containers(), mounted()
    for number, root, name in slots(WORK):
        info = findings(root, name, items, mounts)
        up_ = items.get(name) in ("running", "paused", "restarting")
        print("slot %d: %s" % (number, "up" if up_ else "; ".join("%s %s" % (k, "" if v is True else v) for k, v in info.items() if v) or "nothing to fix"))
        if fix and items.get(name) not in ("running", "paused", "restarting") and any(info.values()):
            subprocess.run([sys.executable, os.path.abspath(__file__), "_recover"],
                           env=dict(os.environ, CHR_BED_SLOT=str(number)), check=True)


def recover():
    if containers().get(NAME) in ("running", "paused", "restarting"): return
    down("recovery")


SMALL = ("configs", "mods", "servermods", "mpmissions", "Steam", "keys", ".local", ".config")     # copied: the live server or an operator changes these


def plain():
    """storage = "bind": a private folder with copies of the small parts. -> docker options that add the big parts read-only."""
    if any(m == M or m.startswith(M + "/") for m in mounted()): sys.exit("something is mounted below " + M)
    step("delete plain folder", lambda: sudo("rm", "-rf", M)); os.makedirs(M)
    names = sudo("ls", "-A", VOL).split("\n")
    binds = [n for n in names if n and n not in SMALL + ("steamapps", "Arma3.cfg")]
    for n in SMALL:
        if n in names: step("copy " + n, lambda: sudo("cp", "-a", VOL + "/" + n, M + "/" + n))
    # one bind per Workshop item, so that a fetched item can stand beside them
    items = {i: VOL for i in sudo("ls", VOL + "/" + W).split()}
    if os.path.isdir(ROOT + "/upper/" + W): items.update({i: ROOT + "/upper" for i in os.listdir(ROOT + "/upper/" + W)})
    sudo("mkdir", "-p", M + "/" + W); sudo("chown", "-R", OWNER, M + "/steamapps"); sudo("chown", OWNER, M)
    mounts = [(VOL, n) for n in binds] + [(root, W + "/" + i) for i, root in items.items()]
    return [x for root, n in mounts for x in ("-v", "%s/%s:/home/container/%s:ro" % (root, n, n))]


def mount():
    for d in ("upper", "work", "runs"): os.makedirs(ROOT + "/" + d, exist_ok=True)      # a new slot starts empty
    if BIND: return plain()
    os.makedirs(M, exist_ok=True)
    if M not in mounted() and not os.path.ismount(M):
        step("mount", lambda: sudo("mount", "-t", "overlay", "overlay", "-o", "lowerdir=%s,upperdir=%s/upper,workdir=%s/work" % (VOL, ROOT, ROOT), M))
        sudo("chown", OWNER, M)
    return []


def lifecycle(fn):
    def wrapped(*args, **kwargs):
        if LIVE == NAME or re.fullmatch(re.escape(NAME) + r"-hc[0-9]+", LIVE):
            sys.exit("test name overlaps live server")
        return locked(ROOT + "/.lifecycle", lambda: fn(*args, **kwargs))
    return wrapped


PRE_CPP = '''// Written by test/bed.py (--preinit, --clear-var): runs before the other addons' preInit.
class CfgPatches { class chrt_pre { units[] = {}; weapons[] = {}; requiredVersion = 2.18; requiredAddons[] = {"A3_Functions_F"}; }; };
class CfgFunctions { class chrt_pre { class p { file = "\\chrt_pre"; class pre { preInit = 1; }; }; }; };
'''


def stored_names(data, prefixes):
    """Names in a profile's variable file (bytes) that start with a prefix. The game lists none on a multiplayer server (allVariables profileNamespace is empty)."""
    return sorted({m.decode().lower() for p in prefixes for m in re.findall(rb"(?i)(?<![\w])" + re.escape(p.encode()) + rb"\w*(?=\0)", data)})


def pre_addon(preinit, names, everywhere=False):
    """The files of the addon that clears stored variables of the copied profile and runs --preinit: {name: text}, {} if not needed."""
    if not (preinit or names): return {}
    sqf = '''if (isServer) then {
	{ profileNamespace setVariable [_x, nil]; diag_log text ("CHRT|cleared|" + _x) } forEach %s;
};
''' % a3gm.sqf(names)
    files = {"config.cpp": PRE_CPP}
    if preinit:
        with open(preinit, encoding="utf8") as f: files["user.sqf"] = f.read()
        sqf += '''%s { call compile preprocessFileLineNumbers "\\chrt_pre\\user.sqf"; diag_log text "CHRT|preinit|%s|ok" };
''' % ("call" if everywhere else "if (isServer) then", clean_label(os.path.basename(preinit)))
    files["fn_pre.sqf"] = sqf
    return files


def newest(folder):
    """The newest file time below a mod folder: shows a stale build."""
    times_ = [os.path.getmtime(os.path.join(d, f)) for d, _, fs in os.walk(folder) for f in fs]
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(max(times_))) if times_ else "no files"


def build_hash(folder):
    """One hash over the names and contents of a build's PBO files."""
    import hashlib
    h = hashlib.sha256()
    for f in sorted(os.listdir(folder)):
        if f.endswith(".pbo"):
            with open(folder + "/" + f, "rb") as p: h.update(("%s %s\n" % (f, hashlib.sha256(p.read()).hexdigest())).encode())
    return h.hexdigest()


def unseen(texts, lines):
    """The texts that no log line contains yet."""
    return [t for t in texts if not any(t in l for l in lines)]


def wait_ready(texts, var, limit, t0):
    """After the boot line: wait for the mods' own start-up work. The server stays up on a timeout."""
    end = time.time() + limit
    while left := unseen(texts, logs()):
        if not running(): sys.exit("the test server stopped while waiting for: " + ", ".join(left))
        if time.time() > end:
            sys.exit("not ready after %d s, never logged: %s\n%s\nThe server is still up." % (limit, ", ".join(left), "\n".join(logs("--tail", "15"))))
        time.sleep(1)
    while var:
        code = 'private _v = missionNamespace getVariable %s; !isNil "_v" && { !(_v isEqualType true) || { _v } }' % a3gm.sqf(var)
        if '",true]' in (run(code, 60, "ready " + var)[1] or ""): break
        if time.time() > end: sys.exit("not ready after %d s: %s is not set. The server is still up." % (limit, var))
        time.sleep(2)
    return round(time.time() - t0)


def up(profile, mod=None, *args, **kwargs):
    if profile in PROFILES and profile != "live" and not mod and not C["build"]:
        sys.exit("give --mod DIR or --no-mod (no build command is set)")
    return start(profile, mod, *args, **kwargs)


def timer(times, clock=time.monotonic):
    previous = clock()
    def mark(name):
        nonlocal previous
        now = clock()
        times[name] = round(now - previous, 3)
        previous = now
    return mark


@lifecycle
def start(profile, mod=None, bridge=None, workshop=(), hc=0, idle=20, localmod=(), servermod=(),
          ready_when=(), ready_var=None, ready_timeout=300, preinit=None, preinit_all=None, clear_var=(), clear_prefix=()):
    how = dict(locals()); times = {}; mark = timer(times)      # how: to start the same again (scenario fps)
    p = PROFILES.get(profile) or sys.exit("profile: one of " + ", ".join(PROFILES))
    if running(): sys.exit("a test server is already up (bed.py status); one at a time: bed.py down first")
    if profile == "inspect" and SLOT != "1": sys.exit("inspect binds host ports: slot 1 only")
    if hc and profile == "map": sys.exit("the plain test mission has no headless client slot: use antistasi, live or inspect")
    live = profile == "live"; no_mod = mod == "none"
    override = bool(mod or bridge or servermod or preinit or preinit_all or clear_var or clear_prefix)      # not what the live server runs: never a baseline
    if live:
        line = live_line(); mods = mod_list(line, "mod") or sys.exit("no -mod option on the live server's command line")
    for d in (*localmod, *servermod):
        if not os.path.isdir(d + "/addons"): sys.exit("no addons folder in " + d)
    if preinit or preinit_all: open(preinit or preinit_all).close()      # a missing file ends it here, before anything is changed
    if containers().get(NAME) in ("running", "paused", "restarting"): sys.exit("slot is active")
    if live: locked(LOCK + ".guard", take_live, LOCK, lambda n: containers().get(n) in ("running", "paused", "restarting"))
    if os.path.exists(STATE): print("clearing stale slot", SLOT)
    clear_containers()
    mark("remove")
    if os.path.exists(STATE):
        unmount()
        os.unlink(STATE)
    clear_markers()
    if not live: locked(LOCK + ".guard", release_live, LOCK, SLOT)
    # The live profile starts from the live files alone: drop earlier overrides and the old save copy.
    # Only with the overlay unmounted: deleting in its upper folder while mounted hangs the next start.
    if live: unmount()
    if live: step("delete upper overrides", lambda: sudo("rm", "-rf", *(ROOT + "/upper/" + d for d in ("configs", "servermods", "mods"))))
    static = mount()
    mark("mount")

    for role in ("map", "antistasi"):
        dest = M + "/" + PROFILES[role]["cfg"]
        if not os.path.exists(dest):
            with open(HERE + "/cfg/" + role + ".cfg") as f: template = f.read()
            data = template.replace("@JOIN@", secrets.token_urlsafe()).replace("@ADMIN@", secrets.token_urlsafe())
            sudo("install", "-o", UID, "-g", GROUP, "-m", "640", "/dev/stdin", dest,
                 input=data.replace("@MISSION@", C["mission"]))
    build = None
    mod_at = M + ("/mods" if live else "") + "/" + C["mod_folder"] + "/addons"
    with tempfile.TemporaryDirectory() as t:
        if mod == "none":
            if live: sys.exit("--no-mod is for the map profiles: the live copy runs what the live server runs")
            mod = None
        elif not mod and not live:            # what is being tested by default: this checkout
            mod = t + "/" + C["mod_folder"]; r = sh(*C["build"], mod)
            if r.returncode: sys.exit("build: " + r.stderr[-400:])
        if mod:
            pbos = [f for f in os.listdir(mod + "/addons") if f.endswith(".pbo")] or sys.exit("no .pbo in %s/addons" % mod)
            sudo("sh", "-c", 'rm -f "$1"/*.pbo "$1"/*.bisign', "-", mod_at)
            for f in pbos: install(mod + "/addons/" + f, mod_at + "/" + f)
            build = dict(dir="this checkout" if mod.startswith(t) else os.path.abspath(mod), hash=build_hash(mod + "/addons"))
        # the roads of the build under test, for the pictures (tools/draw.py): not always this checkout's plan
        shutil.rmtree(ROOT + "/mod_roads", ignore_errors=True)
        for f in ([f for f in pbos if "north" in f] if mod else []):
            sh(sys.executable, REPO + "/tools/pbo.py", "extract", mod + "/addons/" + f, "data/roads.*", ROOT + "/mod_roads")
    if bridge:
        if not live: sys.exit("--bridge goes with the live profile")
        install(bridge, M + "/" + C["bridge"] + "/addons/a3gm.pbo")
    mark("mod")
    pack([HERE + "/queue_mod", "fn_init.sqf=" + HERE + "/mission/init.sqf"], M + "/@chrt_q/addons/chrt_q.pbo", "chrt_q")
    pack([HERE + "/mission"], M + "/mpmissions/" + C["mission"] + ".pbo", "")
    mark("pack")
    if clear_prefix:
        folder = "%s/%s/home" % (M, C["profiles_path"] if live else "testprofiles")
        data = subprocess.run(["sudo", "-n", "find", folder, "-name", "*.vars.Arma3Profile", "-exec", "cat", "{}", "+"], capture_output=True).stdout
        found = stored_names(data, clear_prefix); clear_var = [*clear_var, *found]
        print("stored variables that start with %s: %s" % (" or ".join(clear_prefix), ", ".join(found) or "NONE FOUND"))
    pre = pre_addon(preinit or preinit_all, list(clear_var), bool(preinit_all))
    if pre:
        with tempfile.TemporaryDirectory() as t:
            for n, text in pre.items():
                with open(t + "/" + n, "w", encoding="utf8") as f: f.write(text)
            pack([t], M + "/@chrt_pre/addons/chrt_pre.pbo", "chrt_pre")
    sudo("rm", "-rf", M + "/chrtest/q"); sudo("install", "-d", "-m", "777", M + "/chrtest", Q)
    for n in range(1, FILES + 1):             # one sparse fixed-size file per command (test/mission/init.sqf)
        with open("%s/%d.sqf" % (Q, n), "wb") as f: f.truncate(SIZE)
    mark("queue")

    # server settings. Lines with passwords are written, never printed.
    binds = ["127.0.0.1"]; password = ""
    if live:                                   # the live settings; no network, so no join password is needed
        cfg = sudo("cat", VOL + "/" + C["live_config"])
        cfg = re.sub(r'(?m)^\s*hostname\s*=.*$', 'hostname = "private test (not the real server)";', cfg)
        cfg = re.sub(r'(?m)^\s*password\s*=.*$', 'password = "";', cfg)
    elif profile == "inspect":                 # joinable from this machine's own networks, no join password
        sudo("rm", "-rf", M + "/mpmissions/" + C["inspect_mission"])
        pack([HERE + "/inspect"], M + "/mpmissions/" + C["inspect_mission"] + ".pbo", "")   # packed: a client that joins a folder mission crashed
        base = sudo("cat", M + "/" + PROFILES["map"]["cfg"])
        cfg = 'password = "";\nhostname = "chr inspection (private)";\n' + "\n".join(
            l for l in base.split("\n") if not re.match(r'(?i)\s*(password\s*=|class Missions|hostname)', l))
        cfg += '\nheadlessClients[] = {"127.0.0.1"}; localClient[] = {"127.0.0.1"}; requiredSecureId = 0;\n'
        cfg += 'class Missions { class T { template = "' + C["inspect_mission"] + '"; difficulty = "Regular"; }; };\n'
        binds += [a.split()[3].split("/")[0] for a in sh("ip", "-4", "-o", "addr", "show", "scope", "global").stdout.split("\n")
                  if a and not re.match(r"(br-|docker|pterodactyl|veth)", a.split()[1])]
    else:
        cfg = None
        found = re.search(r'(?m)^\s*password\s*=\s*"([^"]*)"', sudo("cat", M + "/" + p["cfg"]))
        password = found[1] if found else ""
    if cfg: sudo("install", "-o", UID, "-g", GROUP, "-m", "640", "/dev/stdin", M + "/" + p["cfg"], input=cfg)
    mark("settings")

    base = ["docker", "run", "-d", "--cpuset-cpus", CORES, "--user", USER,
            "-v", M + ":/home/container", "-w", "/home/container", "--tmpfs", "/tmp:rw,exec,size=100M"] + RUNTIME
    base[base.index("-w"):base.index("-w")] = static
    extra = ""; local = {}
    for i in workshop:                         # only what is on disk: bed.py fetch downloads into the test copy
        if not any(os.path.isdir("%s/%s/%s" % (d, W, i)) for d in ([VOL, ROOT + "/upper"] if BIND else [M])):
            sys.exit("Workshop item %s is not on disk: test/bed.py fetch %s" % (i, i))
        if not live or "/%s;" % i not in mods + ";": extra += ";%s/%s" % (W, i)
    for kind, dirs in ("x", localmod), ("s", servermod):      # mod folders of ours (with addons/), copied into the test copy
        for n, d in enumerate(dirs):
            to = "@chrt_%s%d" % (kind, n)
            own = "servermods/" + os.path.basename(os.path.abspath(d))      # the live server has one of this name: ours takes its place
            if kind == "s" and live and os.path.isdir(M + "/" + own): to = own
            sudo("rm", "-rf", M + "/" + to); sudo("cp", "-r", d, M + "/" + to); sudo("chown", "-R", OWNER, M + "/" + to)
            local[to] = dict(dir=os.path.abspath(d), newest=newest(d)); print("%s: %s, newest file %s" % (to, d, local[to]["newest"]))
            if kind == "x": extra += ";" + to
    server = [n for n in local if n.startswith("@chrt_s")] + (["@chrt_q"] if p["queue_mod"] else [])     # only the server gets these
    if live:
        port = C["live_port"]; mods += extra
        server = (mod_list(line, "serverMod") or C["framework"] + ";" + C["bridge"]).split(";") + server
        # the bridge's spool: bed.py gm, or any program of this user, drops command files in its inbox
        sudo("rm", "-rf", SPOOL); sudo("install", "-d", "-o", UID, "-g", GROUP, "-m", "777", SPOOL, SPOOL + "/inbox")
        base += ["-v", SPOOL + ":/gm_spool"]
        srv, client = mod_args(mods + (";@chrt_pre" if preinit_all else ""), "@chrt_pre" if pre and not preinit_all else "", server)
        cmd = base + ["--name", NAME, "--memory", C["memory"], "--network", "none", IMAGE, "./arma3server_x64", "-limitFPS=50",
                      "-world=empty", "-cfg=/home/container/" + C["basic"], "-autoInit", *srv, "-config=" + p["cfg"],
                      "-port=%d" % port, "-name=" + C["live_name"], "-profiles=/home/container/" + C["profiles_path"], "-filePatching"]
    else:
        port = C["port"]
        mods = (";".join("%s/%s" % (W, i) for i in C["base_mods"] + p["ids"]) + extra + ("" if no_mod else ";" + C["mod_folder"])).lstrip(";")
        srv, client = mod_args(mods + (";@chrt_pre" if preinit_all else ""), "@chrt_pre" if pre and not preinit_all else "", server)
        # host ports only for slot 1 (inspect joins through them); a second bed would collide on them
        ports = [x for ip in binds for x in ("-p", f"{ip}:{port}-{port+3}:{port}-{port+3}/udp")] if SLOT == "1" else []
        cmd = base + ["--name", NAME, "--memory", C["memory"]] + ports + [IMAGE, "./arma3server_x64", "-port=%d" % port, "-config=" + p["cfg"],
                      "-cfg=" + C["basic"], "-profiles=testprofiles", "-name=chrtest", "-filePatching", "-autoInit", "-limitFPS=50",
                      "-world=empty", *srv]
    t0 = time.time()
    r = sh(*cmd)
    if r.returncode: sys.exit("docker run: " + r.stderr.strip()[-400:])
    mark("run")
    run_dir = "%s/runs/%s-%s" % (ROOT, time.strftime("%Y%m%d-%H%M%S"), profile); os.makedirs(run_dir)
    st = dict(profile=profile, start=how, override=override, started=t0, idle=idle, hc=hc, run=run_dir, port=port, binds=binds, added=extra,
              build=build, local=local, storage=C["storage"], preinit=preinit or preinit_all, cleared=list(clear_var),
              server_mods=srv, client_mods=client,
              mods=mods.replace(extra, "") if extra else mods)
    json.dump(st, open(STATE, "w"))
    while not any("CHRT|boot|" in l for l in logs()):
        if not running(): sys.exit("the test server stopped while starting:\n" + "\n".join(logs("--tail", "15")))
        if time.time() - t0 > 900: sys.exit("no boot line after 15 minutes (bed.py down to stop it)")
        time.sleep(1)
    st["boot_s"] = round(time.time() - t0); json.dump(st, open(STATE, "w"))
    mark("boot")
    for i in range(hc):                        # real headless clients, like the live server's
        r = sh(*base, "--name", "%s-hc%d" % (NAME, i + 1), "--memory", C["hc_memory"], "--network", "container:" + NAME, IMAGE,
               "./arma3server_x64", "-client", "-connect=127.0.0.1", "-port=%d" % port, "-password=" + password,
               "-profiles=hcprofiles%d" % (i + 1), "-name=chrhc%d" % (i + 1), "-limitFPS=50", "-world=empty", *client)
        if r.returncode: sys.exit("headless client: " + r.stderr.strip()[-300:])
    mark("clients")
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "_watch"], start_new_session=True,
                     stdout=open(ROOT + "/watch.log", "a"), stderr=subprocess.STDOUT)
    mark("watcher")
    st["steps_s"] = times
    json.dump(st, open(STATE, "w"))
    print("seconds:", " ".join("%s=%.3f" % pair for pair in times.items()))
    print("up: %s, ready after %d s%s. Stops itself after %d min without a command. Run folder: %s"
          % (profile, st["boot_s"], ", %d headless client(s) starting" % hc if hc else "", idle, run_dir))
    for l in logs():
        if re.search(C["log_lines"] + r"|CHRT\|(cleared|preinit)\|", l): print("  " + l.strip())
    if st["preinit"] and unseen(["CHRT|preinit|"], logs()):
        sys.exit("%s did not finish: %s. The server is still up." % (st["preinit"], "; ".join(parse_errors(logs())) or "no error logged"))
    texts = [*C["ready_when"], *ready_when]
    if texts or ready_var:
        st["ready_s"] = wait_ready(texts, ready_var, ready_timeout, t0)
        json.dump(st, open(STATE, "w")); print("ready after %d s" % st["ready_s"])


def clear_markers():
    for f in os.listdir(ROOT):
        if f.startswith(("busy.", "watcher.")) and not alive(ROOT + "/" + f):
            try: os.unlink(ROOT + "/" + f)
            except FileNotFoundError: pass


@lifecycle
def down(why="asked", expected=None):
    if why == "recovery" and containers().get(NAME) in ("running", "paused", "restarting"): return
    try: st = state()
    except ValueError: st = None
    if expected and (not st or expected != st["run"] or idle_s(st) <= st["idle"] * 60): return

    if st and running():
        try: report()
        except Exception as e: print("report not written:", e)
    names = clear_containers()
    unmount()
    if os.path.exists(SPOOL): sudo("rm", "-rf", SPOOL)
    clear_markers()
    if os.path.exists(STATE): os.unlink(STATE)
    locked(LOCK + ".guard", release_live, LOCK, SLOT)
    print("down (%s): stopped %s" % (why, ", ".join(names) or "nothing"))


def idle_s(st, root=None):
    """Seconds since the last command ended; 0 while one runs."""
    root = root or ROOT
    for f in os.listdir(root):
        if f.startswith("busy."):
            if alive(root + "/" + f): return 0
            try: os.unlink(root + "/" + f)
            except FileNotFoundError: pass
    last = os.path.getmtime(root + "/last") if os.path.exists(root + "/last") else 0
    return time.time() - max(last, st["started"] + st.get("boot_s", 0))


def watch():
    path = marker("watcher")
    try: watch_run()
    finally: os.unlink(path)


def watch_run():
    initial = state()
    while initial:
        time.sleep(30)
        st = state()
        if not st or st["run"] != initial["run"] or not running(): return
        if idle_s(st) > st["idle"] * 60:
            print(time.strftime("%F %T"), "idle for %d min: stopping" % st["idle"], flush=True)
            down("idle", st["run"])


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
            j = s.find("*/", i + 2); j = len(s) if j < 0 else j + 2
            out.append("\n" * s.count("\n", i, j)); i = j; continue      # line numbers stay right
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


def fresh(lines, tok, seen):
    """The rows after number `seen` that are whole, in order -> [(number, tag, text)]. A row still arriving holds back the later ones."""
    parts, mark = {}, "CHRT@%s|" % tok
    for l in lines:
        if mark in l:
            seq, i, n, tag, chunk = l[l.index(mark) + len(mark):].split("|", 4)
            if int(seq) > seen: parts.setdefault(int(seq), [tag, {}, int(n)])[1][int(i)] = chunk
    out = []
    for seq, (tag, ch, n) in sorted(parts.items()):
        if len(ch) < n: break
        out.append((seq, tag, "".join(ch[i] for i in range(n))))
    return out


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


def own_error(lines, code):
    """Did an error in these log lines happen in this code? The game quotes the code around an error; compare it without white space."""
    flat = lambda t: re.sub(r"\s", "", t)
    code, quote = flat(code), None
    for l in lines:
        l = STAMP.sub("", l)
        if l.startswith("Error in expression <"): quote = [l[21:]]
        elif quote is not None and l.startswith("  Error position:"):
            text = flat("".join(quote)).removesuffix(">"); quote = None
            if len(text) > 3 and text in code: return True
        elif quote is not None: quote.append(l)
    return False


def known(profile):
    f = "%s/known_errors/%s.txt" % (HERE, profile)
    return [l.strip() for l in open(f) if l.strip() and not l.startswith("#")] if os.path.exists(f) else []


def split_new(errors, profile):
    k = known(profile); return [e for e in errors if not any(x in e for x in k)]


def clean_label(label):
    return re.sub("[^A-Za-z0-9._-]", "_", label)[:60] or "script"


def save_script(folder, code, label):
    import fcntl
    os.makedirs(folder + "/scripts", exist_ok=True)
    with open(folder + "/scripts/.lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        numbers = [int(m[1]) for f in os.listdir(folder + "/scripts") if (m := re.match(r"^([0-9]+)-", f))]
        n = max(max(numbers, default=0), len(records(folder, "commands"))) + 1
        path = "scripts/%03d-%s.sqf" % (n, clean_label(label))
        with open(folder + "/" + path, "x", encoding="utf8", newline="") as f: f.write(code)
        return path


def parse_verdict(raw):
    try:
        name, ok, text = json.loads(raw)
        if isinstance(name, str) and isinstance(ok, bool) and isinstance(text, str):
            return name, ok, text
    except (TypeError, ValueError):
        pass
    return "malformed verdict", False, raw


def record_command(st, label, script, tok, t0, lines, started, outcome, result=None, on="server", args=None):
    rows = join_parts(lines, tok)
    fps = [float(v) for t, v in rows if t == "__fps" and "<part lost>" not in v]
    rows = [r for r in rows if r[0] != "__fps"]
    errors = parse_errors(lines); new = split_new(errors, st["profile"])
    rec = dict(t=time.strftime("%H:%M:%S"), label=label, seconds=round(time.time() - t0), fps=fps,
               rows=len(rows), errors=errors, new=new, result=result, script=script, started=started, outcome=outcome, on=on, args=args)
    with open(st["run"] + "/commands.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
    with open(st["run"] + "/out.jsonl", "a") as f: f.write(json.dumps(dict(label=label, rows=rows)) + "\n")
    # Packaged scenarios produce their verdicts in Python and must not emit this tag too.
    for tag, raw in rows:
        if tag == "verdict": verdict(*parse_verdict(raw))
    return rows, result, new


ON_ROW = None                                      # scenario --follow: print rows as they come


def send(body):
    """Write one command into the next queue file the server has not read yet."""
    import fcntl
    boot = [l for l in logs("-t") if "CHRT|boot|" in l] or sys.exit("the test server has not booted (no CHRT|boot line)")
    boot_t = datetime.datetime.fromisoformat(boot[-1].split()[0][:26].rstrip("Z")).replace(tzinfo=datetime.timezone.utc).timestamp()
    with open(Q + "/.lock", "a+") as lock:         # two callers must not pick the same file
        fcntl.flock(lock, fcntl.LOCK_EX); lock.seek(0)
        n = max(int((time.time() - boot_t) / TICK) + 4, int(lock.read().strip() or 0) + 1)
        if n > FILES: sys.exit("command files used up: bed.py down, then up again")
        with open("%s/%d.sqf" % (Q, n), "r+b") as f: f.write(body.ljust(SIZE))
        lock.seek(0); lock.truncate(); lock.write(str(n)); lock.flush()


def hc_body(rid, code, owner):
    """A command that runs the code on a headless client. It logs there, so nothing has to come back through the mission's remote rules."""
    return '''%s
[[%s, %s], {
	params ["_c", "_id"];
	diag_log text ("CHRT|start|" + _id);
	private _r = call compile _c;
	diag_log text ("CHRT|done|" + str [_id, if (isNil "_r") then { "nil" } else { _r }]);
}] remoteExec ["spawn", %d]; "sent"''' % (rid, a3gm.sqf(code), a3gm.sqf(rid), owner)


def hc_owner(n):
    """The network id of headless client n (1 is <name>-hc1). Every client writes its own into its own log."""
    name = "%s-hc%d" % (NAME, n)
    if n < 1 or not running(name): sys.exit("headless client %d is not running (the bed has %d)" % (n, (state() or {}).get("hc", 0)))
    for _ in range(3):
        ids = [l.split("CHRT|hc|")[1].strip() for l in logs(name=name) if "CHRT|hc|" in l]
        if ids: return int(ids[-1])
        send(b'//ID hc\n{ if (!isServer) then { diag_log text ("CHRT|hc|" + str clientOwner) } } remoteExec ["call", 0]; true'); time.sleep(10)
    sys.exit("headless client %d has not joined the mission yet" % n)


def run(code, timeout=600, label="script", args=None, hc=0, on_row=None, stop="own"):
    """Run SQF on the test server, or on headless client hc -> (rows [(tag, text)], result text or None, new script errors during the run).
    stop: end early on an error in this script ("own"), on any new error ("any") or never ("no")."""
    st = state()
    if not st or not running(): sys.exit("the test bed is not up: test/bed.py up <profile>")
    tok = "%d-%d" % (os.getpid(), time.time() * 1000 % 10**9); rid = "//ID " + tok
    on = "hc%d" % hc if hc else "server"; name = NAME + ("-" + on if hc else ""); on_row = on_row or ON_ROW
    own = strip_comments(code).replace("call CHRT_out", "call _chrtOut")
    text = PRE.replace("TOK", tok).replace("ARGSQF", "" if args is None else a3gm.sqf(args)) + own + POST
    body = (hc_body(rid, text, hc_owner(hc)) if hc else rid + "\n" + text).encode()
    script = save_script(st["run"], code, label)
    record = lambda lines, started, outcome, result=None: record_command(st, label, script, tok, t0, lines, started, outcome, result, on, args)
    t0 = time.time()
    if len(body) > SIZE:
        record([], False, "too long")
        sys.exit("script too long for one command file; split it")
    busy = marker("busy"); seen = 0; told = []; last_look = False
    try:
        since = str(int(t0) - 1)
        send(body)
        while True:
            time.sleep(2)
            lines = logs("--since", since, name=name)
            a = next((i for i, l in enumerate(lines) if "CHRT|start|" in l and rid in l), None)
            b = next((i for i, l in enumerate(lines) if "CHRT|done|" in l and rid in l), None)
            mine = lines[a:b + 1 if b is not None else None] if a is not None else []
            for seq, tag, value in fresh(mine, tok, seen) if on_row else ():
                seen = seq
                if tag != "__fps": on_row(tag, value)
            if b is not None: break
            for e in split_new(parse_errors(mine), st["profile"]):
                if e not in told: told.append(e); print("ERROR after %d s: %s" % (time.time() - t0, e), file=sys.stderr, flush=True)
            if told and (stop == "any" or stop == "own" and own_error(mine, own)):
                if last_look:                      # one more poll first: some errors do not stop the script
                    record(mine, True, "script error")
                    print("the script stopped on an error", file=sys.stderr); sys.exit(4)
                last_look = True
            stopped = not running() or bool(hc) and not running(name)
            if time.time() - t0 > timeout or stopped:
                record(mine, a is not None, "server stopped" if stopped else "timeout")
                if stopped: sys.exit("the test server stopped during the run")
                print("The script may still be running on the server. Use down then up to clear it.", file=sys.stderr)
                for e in told: print("ERROR during the run:", e, file=sys.stderr)
                sys.exit("timeout: no CHRT|done line after %d s (%s)" % (timeout, label))
    finally:
        os.unlink(busy); open(ROOT + "/last", "w").close()
    done = lines[b][lines[b].index("CHRT|done|") + 10:]
    result = None if done.endswith(',"nil"]') else done
    return record(mine, a is not None, "no result" if result is None else "ok", result)


def cli_run(argv, words=None):
    src = argv[0]
    timeout = int(argv[1]) if len(argv) > 1 and not argv[1].startswith("--") else 600
    label = opt(argv, "--label", "stdin" if src == "-" else os.path.basename(src))
    if src == "-": code = sys.stdin.read()
    else:
        with open(src, encoding="utf8", newline="") as f: code = f.read()
    args = run_args(opt(argv, "--json"), words)
    out = open(opt(argv, "--out"), "a", encoding="utf8") if "--out" in argv else None
    follow = "--follow" in argv

    def on_row(tag, text):
        if follow: print("%s|%s" % (tag, text), flush=True)
        if out: print(json.dumps([tag, text]), file=out, flush=True)
    rows, result, new = run(code, timeout, label, args, int(opt(argv, "--hc", 0)), on_row if follow or out else None,
                            "no" if "--no-stop" in argv else "any" if "--stop-on-error" in argv else "own")
    if not follow:
        for tag, text in rows: print("%s|%s" % (tag, text))
    for e in new: print("ERROR:", e, file=sys.stderr)
    if result is None:                         # a script that does not compile ends like this, silently
        print("the script returned nothing: it did not compile, or it ended without a value", file=sys.stderr); sys.exit(2)
    print("done|" + result)
    if any(tag == "verdict" and not parse_verdict(raw)[1] for tag, raw in rows): sys.exit(3)


def run_args(value, words):
    """What the script gets as _this: --json VALUE as it is, the words after -- as a list, else nothing."""
    if value is not None and words is not None: sys.exit("choose --json or -- ARG")
    if value is not None:
        try: return json.loads(value)
        except ValueError as e: sys.exit("--json: " + str(e))
    return None if words is None else [a3gm.arg(w) for w in words]


# ---------- a script without a game

def lint_text(text):
    """A rough check -> [(line, message)]: brackets, quotes, comments, and a statement that starts where the one before has no semicolon."""
    out, stack, i, line, n = [], [], 0, 1, len(text); pairs = {")": "(", "]": "[", "}": "{"}
    code = []                                  # the text with strings and comments blanked, for the semicolon check
    while i < n:
        c = text[i]
        if c in "\"'":
            j = i + 1
            while j < n and (text[j] != c or text[j + 1:j + 2] == c): j += 2 if text[j] == c else 1
            if j >= n: out.append((line, "string is never closed")); break
            code.append("S" + "\n" * text.count("\n", i, j)); line += text.count("\n", i, j); i = j + 1; continue
        if text.startswith("//", i):
            j = text.find("\n", i); i = n if j < 0 else j; continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0: out.append((line, "comment is never closed")); break
            code.append("\n" * text.count("\n", i, j)); line += text.count("\n", i, j); i = j + 2; continue
        if c in "([{": stack.append((c, line))
        elif c in ")]}":
            if not stack or stack[-1][0] != pairs[c]:
                out.append((line, "%s without %s%s" % (c, pairs[c], " (open: %s from line %d)" % stack[-1] if stack else ""))); break
            stack.pop()
        elif c == "\n": line += 1
        code.append(c); i += 1
    else:
        out += [(at, "%s is never closed" % c) for c, at in stack]
    before = ""
    for k, l in enumerate("".join(code).split("\n"), 1):
        l = l.strip()
        if re.match(r"(private\s|if\s*\(|while\s*\{|for\s+S|waitUntil\s*\{|_\w+\s*=[^=])", l) and re.search(r"[\w)\]}]$", before) \
                and not re.search(r"(^#.*|^[A-Z][A-Z0-9_]+(\(.*\))?|\b(then|else|do|call|spawn|exitWith|params|and|or|not|return|=))$", before):
            out.append((k, "no semicolon before this line"))
        if l: before = "" if l.startswith("#") else l
    return sorted(out)


def lint(files, compiled=False):
    """lint FILE ... [--compile]: rough check without a game; --compile lets the running test server compile each file (nothing runs)."""
    bad = 0
    for f in files:
        with open(f, encoding="utf8") as h: text = h.read()
        found = ["line %d: %s" % x for x in lint_text(text)]
        if compiled:
            name = "lint-%d-%d.sqf" % (os.getpid(), time.time() * 1000 % 10**9)      # a new name each time: the server keeps what it first read of a file
            with open(Q + "/" + name, "w", encoding="utf8") as h: h.write(text)
            _, _, new = run('private _c = compile preprocessFileLineNumbers "chrtest\\q\\%s"; true' % name, 60, "lint " + os.path.basename(f), stop="no")
            found += sorted({"server: " + e for e in new})
        bad += bool(found)
        for x in found or ["ok"]: print("%s: %s" % (f, x))
    if not compiled: print("a rough check: brackets, quotes, comments, missing semicolons. Wrong commands need --compile on a running bed.")
    return not bad


# ---------- status, errors

def slots(work):
    out = []
    for entry in os.scandir(work):
        if not entry.is_dir(follow_symlinks=False) or not entry.name.startswith("test"): continue
        suffix = entry.name[4:]
        if not suffix or (valid_slot(suffix) and suffix != "1"):
            out.append((int(suffix or "1"), entry.path, C["prefix"] + suffix))
    return sorted(out)


def records(folder, name):
    try:
        with open(os.path.join(folder, name + ".jsonl")) as f:
            return [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        return []


def totals(folder):
    checks = [v for v in records(folder, "verdicts") if not v.get("picture")]
    cmds = records(folder, "commands")
    passed = sum(bool(v["ok"]) for v in checks)
    return passed, len(checks) - passed, cmds, sum(bool(c["new"]) for c in cmds)


def slot_rows(work, active, memory):
    for number, root, name in slots(work):
        try:
            with open(root + "/bed.json") as f: st = json.load(f)
        except FileNotFoundError:
            st = {}
        row = dict(slot=number, state="up" if name in active else "STOPPED" if st else "down",
                   profile=st.get("profile"), minutes=None, idle=None, limit=st.get("idle"),
                   memory=memory.get(name), last=None, passed=0, failed=0, new_errors=0)
        if st:
            passed, failed, cmds, new = totals(st["run"])
            row.update(minutes=int((time.time() - st["started"]) / 60), idle=int(idle_s(st, root) / 60),
                       passed=passed, failed=failed, new_errors=new)
            if cmds: row["last"] = {k: cmds[-1][k] for k in ("t", "label", "seconds")}
        yield row


def status_all(work, as_json):
    names = sh("docker", "ps", "--format", "{{.Names}}", check=True).stdout.splitlines()
    active = [name for _, _, name in slots(work) if name in names]
    memory = {}
    if active:
        stats = sh("docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.MemUsage}}", *active)
        memory = dict(line.split("|", 1) for line in stats.stdout.splitlines() if "|" in line)
    rows = list(slot_rows(work, active, memory))
    if as_json: return print(json.dumps(rows))
    for r in rows:
        last = "{t} {label} {seconds}s".format(**r["last"]) if r["last"] else "-"
        print(("{slot} {state} {profile} | up {minutes} min | idle {idle}/{limit} | {memory} | "
               "{last} | passed {passed} failed {failed} | commands with new errors {new_errors}")
              .format(**dict({k: "-" if v is None else v for k, v in r.items()}, last=last)))


def report_all(work):
    import html
    from urllib.parse import quote
    runs = []
    for number, root, _ in slots(work):
        if not os.path.isdir(root + "/runs"): continue
        for entry in os.scandir(root + "/runs"):
            if entry.is_dir(follow_symlinks=False) and re.fullmatch(r"\d{8}-\d{6}-.+", entry.name):
                runs.append((entry.name, number, entry.path))
    with open(os.path.join(work, "runs.html"), "w", encoding="utf8") as f:
        f.write("<!doctype html><meta charset=utf-8><title>All runs</title><table><tr><th>Time<th>Slot"
                "<th>Profile<th>Passed<th>Commands<th>Commands with new errors<th>Report</tr>")
        for name, number, folder in sorted(runs, reverse=True):
            page = os.path.join(folder, "report.html")
            if not os.path.exists(page): report(folder)
            link = quote(os.path.relpath(page, work).replace(os.sep, "/"))
            passed, failed, cmds, new = totals(folder)
            f.write('<tr><td>%s<td>%d<td>%s<td>%d of %d<td>%d<td>%d<td><a href="%s">Open</a></tr>'
                    % (name[:15], number, html.escape(name[16:]), passed, passed + failed, len(cmds), new, link))
        f.write("</table>")
    print("report:", os.path.join(work, "runs.html"))


def status():
    h = read_json(LOCK)
    if h: print("live held by slot {slot} since {since}".format(**h))
    st = state()
    if not st: return print("down")
    up_ = running()
    mem = sh("docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", NAME).stdout.strip() if up_ else "-"
    hcs = sum("connected (id=HC" in l for l in logs()) if up_ else 0
    print("%s: %s | up %d min | idle %d of %d min | memory %s | headless clients connected %d of %d | %s"
          % (st["profile"], "running" if up_ else "STOPPED (bed.py down to clear)", (time.time() - st["started"]) / 60,
             idle_s(st) / 60, st["idle"], mem, hcs, st["hc"], st["run"]))
    for n in owned(NAME, containers()):
        line = " ".join(json.loads(sh("docker", "inspect", "-f", "{{json .Args}}", n).stdout))
        print("  %s: -mod %s%s" % (n, mod_list(line, "mod") or "none", " | -serverMod " + mod_list(line, "serverMod") if mod_list(line, "serverMod") else ""))
    if os.path.isdir(SPOOL): print("  bridge spool: %s/inbox (bed.py gm ACTION ...)" % SPOOL)


def log_lines(lines, pattern, tail):
    """-> (the last `tail` matching lines, how many more matched). Lines that could hold a password are dropped."""
    hits = [l.rstrip() for l in lines if re.search(pattern, l) and not re.search("password", l, re.I)]
    return hits[-tail:], max(0, len(hits) - tail)


def show_log(a):
    hc = opt(a, "--hc")
    name = "%s-hc%s" % (NAME, hc) if hc else NAME
    if name not in containers(): sys.exit("no container " + name)
    try: hits, more = log_lines(logs(name=name), a[0], int(opt(a, "--tail", 200)))
    except re.error as e: sys.exit("bad pattern: %s" % e)
    if more: print("(%d earlier matches not shown, --tail N shows more)" % more)
    for l in hits: print(l)
    return bool(hits)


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
    code = ""
    for f in ("lib", name):
        with open("%s/scenarios/%s.sqf" % (HERE, f), encoding="utf8") as h: code += h.read()
    rows, result, new = run("private _args = %s;\n" % a3gm.sqf(args) + code, timeout, name)
    if result is None: sys.exit("scenario %s did not run: %s" % (name, "; ".join(new) or "no result"))
    out = []
    for t, v in rows:
        try: out.append((t, json.loads(v.replace("\\", "\\\\"))))      # SQF writes a backslash as it is
        except ValueError: out.append((t, v))
    return out, new


def verdict(name, ok, text, **more):
    st = state()
    with open(st["run"] + "/verdicts.jsonl", "a") as f: f.write(json.dumps(dict(t=time.strftime("%H:%M:%S"), name=name, ok=ok, text=text, **more)) + "\n")
    print("%s  %s: %s" % ("PASS" if ok else "FAIL", name, text), flush=True); return ok


def picture(pic, name="picture"):
    with open(state()["run"] + "/verdicts.jsonl", "a") as f:
        f.write(json.dumps(dict(t=time.strftime("%H:%M:%S"), name=name, ok=True, text="", picture=pic)) + "\n")
    print("picture:", pic)


def draw_traces(traces, kind, title):
    """The paths on the map project's relief, when its drawing helper is here."""
    sys.path.insert(0, REPO + "/tools")
    try: import draw
    except ImportError: return print("no picture: tools/draw.py is not here")
    pic = "%s/%s-%s.png" % (state()["run"], kind, time.strftime("%H%M%S")); draw.drive(traces, pic, title); picture(pic, kind + " picture")


def pillow():
    try: from PIL import Image, ImageDraw
    except ImportError: print("no picture: Pillow is not installed"); return None, None
    return Image, ImageDraw


def rows_of(rows, tag):
    return [v for t, v in rows if t == tag]


def listed(value):
    return [x for x in (value or "").split(",") if x]


def like(name, patterns):
    """Does a class or model name contain one of the patterns (any case)?"""
    return any(p.lower() in name.lower() for p in patterns)


def campaign_rows(name, args, timeout):
    rows, new = scen(name, args, timeout)
    if rows_of(rows, "nocampaign"): sys.exit("no campaign is running: test/bed.py up live, then scenario campaign")
    if rows_of(rows, "unknown"): print("unknown to Antistasi:", ", ".join(x if isinstance(x, str) else ", ".join(x) for x in rows_of(rows, "unknown")))
    return rows, new


def read_places(a):
    """Words up to the first option -> [[x, y] or "name", ...]: two numbers are a position, anything else is a name."""
    out, num = [], []
    for v in a:
        if v.startswith("--"): break
        try: num.append(float(v))
        except ValueError:
            if num: sys.exit("a position needs two numbers, before: " + v)
            out.append(v); continue
        if len(num) == 2: out.append(num); num = []
    if num: sys.exit("a position needs two numbers")
    return out


def places(a, least=2):
    """The places on the command line -> [(label, [x, y])], on the nearest road; refuses an unknown name or a place further than --snap from a road."""
    snap = float(opt(a, "--snap", 30)); asked = read_places(a); out = []
    if len(asked) < least: sys.exit("give at least %d places: X Y or a marker or town name" % least)
    for want, (label, found, pos, moved) in zip(asked, rows_of(scen("places", [asked, snap], 60)[0], "place"), strict=True):
        label = label or "%d,%d" % tuple(want)
        if not found: sys.exit("no marker or town is called " + label)
        if moved < 0 or moved > snap: sys.exit("%s is %s from the nearest road (--snap M allows more, --snap 0 takes it as it is)" % (label, "more than 1000 m" if moved < 0 else "%d m" % round(moved)))
        if found != "position" or moved >= 1: print("%s: %s at %d,%d, moved %d m to the road" % (label, found, *pos, moved))
        out.append((label, pos))
    return out


def summary(kind, checks):
    """The closing line of a route or drive test from its verdicts [{ok, mode, worst, from, to}]."""
    unit = "m" if kind == "routes" else "s"; text = "%s: %d of %d passed." % (kind, sum(c["ok"] for c in checks), len(checks))
    for mode in dict.fromkeys(c["mode"] for c in checks):
        w = max((c for c in checks if c["mode"] == mode), key=lambda c: c["worst"]); text += " %s: worst stretch off road %d %s (%s to %s)." % (mode, w["worst"], unit, w["from"], w["to"])
    bad = [c for c in checks if not c["ok"]]
    if bad:
        shared = set.intersection(*({c["from"], c["to"]} for c in bad))
        text += " Failing: %d%s." % (len(bad), ", all touch " + " and ".join(sorted(shared)) if shared and len(bad) > 1 else ": " + ", ".join("%s to %s" % (c["from"], c["to"]) for c in bad[:5]))
    return text


COLUMNS = dict(route=["from", "to", "mode", "length", "off", "worst"], drive=["class", "way", "mode", "seconds", "off_s", "worst", "top_speed", "damage"])


def verdict_table(checks, markdown=False):
    """Verdicts as a table. Routes and drives by their numbers; others, and old run folders without numbers, by name and text."""
    out, last = [], None
    for v in checks:
        kind = v["name"].split(" ")[0]; cols = COLUMNS.get(kind) if "worst" in v else None
        head = [*(cols or ["name"]), "result", *([] if cols else ["text"])]
        row = [str(v.get(c, "")) for c in head[:len(cols or [0])]] + ["pass" if v["ok"] else "FAIL"] + ([] if cols else [v["text"]])
        if head != last:
            if markdown: out += ([""] if out else []) + ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
            else: out.append("  ".join(head))
            last = head
        out.append("| " + " | ".join(x.replace("|", "\\|") for x in row) + " |" if markdown else "  ".join(row))
    return "\n".join(out)


def verdicts(a):
    folder = a[0] if a and not a[0].startswith("--") else (state() or sys.exit("down: bed.py verdicts <run folder>"))["run"]
    checks = [v for v in records(folder, "verdicts") if not v.get("picture") and v["name"].startswith(opt(a, "--name", "")) and not ("--failed" in a and v["ok"])]
    print(json.dumps(checks) if "--json" in a else verdict_table(checks, "--markdown" in a))


def s_drive(a):
    """drive PLACE PLACE [--snap M] [--class C ...] [--limit S] [--one-way] [--hc] [--facing-away] [--behaviour CARELESS|SAFE|AWARE|COMBAT] [--passenger] [--max-off S]: tracked AI drives, both ways, car and truck. Behaviour AWARE unless given (a squad's driver; CARELESS keeps to roads best, COMBAT worst). Fails if it does not arrive or leaves the road for more than S seconds in one stretch (default 15; not judged in COMBAT). PLACE: X Y, a marker or a town"""
    import math
    (from_, (x1, y1)), (to, (x2, y2)) = places(a)[:2]; checks = []
    limit = int(opt(a, "--limit", 60 + math.hypot(x2 - x1, y2 - y1) / 3))
    legs = [("there", [x1, y1], [x2, y2])] + ([] if "--one-way" in a else [("back", [x2, y2], [x1, y1])])
    traces, good = [], True
    mode = opt(a, "--behaviour", "AWARE").upper(); max_off = int(opt(a, "--max-off", 15))
    for c in opt(a, "--class", many=True) or ["C_Offroad_01_F", "C_Truck_02_transport_F"]:
        for way, p, q in legs:
            d = dict(scen("drive", [p, q, c, limit, "--hc" in a, "--facing-away" in a, mode, "--passenger" in a], limit + (420 if "--hc" in a else 120))[0]); r, tr = d["drive"], d["trace"]
            off = sum(1 for t in tr if not t[5]); label = "%s %s%s" % (c, way, "" if mode == "AWARE" else " " + mode) + (" led by a passenger" if "--passenger" in a else ""); traces.append((label, tr))
            run_off = max((len(g) for g in "".join("x" if not t[5] else " " for t in tr).split()), default=0)
            top, hurt = max([t[4] for t in tr] or [0]), max([t[6] for t in tr] or [0])
            text = "%s after %d s (%d m straight line), %d s more than 20 m from a road (longest stretch %d s), top speed %d km/h, damage %.2f, simulated on the %s" % (
                r[0], r[1], r[2], off, run_off, top, hurt, r[5])
            if len(r) > 8 and r[8] == "DoNotPlan" and not any(t[4] for t in tr): text += "; the driver never planned a route"
            if r[0] != "arrived":
                text += "; stopped at %s, %d m short; nearest things: %s; broken: %s" % (
                    r[4], r[3], ", ".join("%s %d m" % (n[1] or n[0], n[2]) for n in d.get("near", [])[:6]) or "none", ", ".join(d.get("hit", [])) or "nothing")
            ends = (from_, to) if way == "there" else (to, from_)
            checks.append(dict(ok=r[0] == "arrived" and (run_off <= max_off or mode == "COMBAT"), seconds=r[1], off_s=off, worst=run_off, top_speed=top, damage=hurt,
                               mode=mode, way=way, **{"class": c, "from": ends[0], "to": ends[1]}))
            good &= verdict("drive " + label, text=text, trace=tr, **checks[-1])
    print(summary("drives", checks))
    draw_traces(traces, "drive", "%s to %s" % (from_, to))
    return good


def s_site(a):
    """site MARKER ... [--from X Y ...] [--where] [--floor H]: a stand-in rebel beside each site (campaign running; --from: one place for all, or one per marker; else on land 100 m off); what spawned, and is anyone stuck. --where says what each man stands on; --floor H (above sea level) fails men under that floor"""
    from collections import Counter
    marks = a[:next((i for i, v in enumerate(a) if v.startswith("--")), len(a))]; spots = [float(v) for v in opt(a, "--from", many=True)]
    floor = float(opt(a, "--floor")) if "--floor" in a else False; good = True
    if len(spots) % 2 or len(spots) // 2 not in (0, 1, len(marks)): sys.exit("--from needs X Y once, or once for every marker")
    rows, _ = campaign_rows("site", [marks, [list(p) for p in zip(spots[::2], spots[1::2])], floor], 300)
    if not rows_of(rows, "site"): return verdict("site", False, "no such site: " + ", ".join(marks))
    for m, side, saved, units, veh, flags, floating, under, pos, *more in rows_of(rows, "site"):
        near, spot, sea, gear, high, men = more[0] if more else (units, None, [], [], [], [])      # rows of an older site.sqf end at the position
        text = "held by %s, %d in its garrison list, %d soldiers of its own%s and %d vehicles there, %d flag(s), at %s" % (
            side, saved, units, "" if near == units else ", %d within 250 m" % near, veh, flags, pos[:2])
        if spot: text += "; stand-in at %d,%d" % tuple(spot)
        if high: text += "; over 3 m up, standing on: " + ", ".join("%s %d" % x for x in Counter(high).items())
        for what, them in ("in the air", floating), ("under the ground", under), ("in the water", sea), ("gear in the water", gear):
            if them: text += "; %s: %s" % (what, them)
        where = Counter(w[0] for w in men)
        if "--where" in a or floor is not False: text += "; where: " + ", ".join("%s %d" % x for x in where.items())
        good &= verdict("site " + m, not floating and not under and not sea and not where["under floor"] and (units > 0 or saved == 0), text, **(dict(men=men) if "--where" in a else {}))
        if "--where" in a:
            for w in sorted(men): print("    %s, %d m from the marker, %.1f m above the terrain, on %s%s" % (*w[:4], ", under " + w[4] if w[4] else ""))
    return good


def baseline_allowed(st):
    return st.get("override") is False and not st.get("added") and "load_s" in st


def town_check(current, support, order=None):
    names = [name for name, _ in current]
    gov, reb = support
    if len(gov) != len(reb) or not gov: return False, "missing or inconsistent support arrays"
    if len(names) != len(set(names)): return False, "ambiguous town names"
    if order is None and len(names) == len(gov): order = names
    if not order or len(order) != len(gov) or len(set(order)) != len(order):
        return False, "town order unknown, run a clean campaign on this save first"
    actual = dict(current)
    bad = [n for n, g, r in zip(order, gov, reb) if actual.get(n) != [g, r]]
    known = set(order)
    added = [n for n in names if n not in known]
    # the save holds the values by position, without names: they can only be given back if new towns come last
    moved = bad and added and names.index(added[0]) < len(order)
    return not bad, "towns %d (save %d), new to the save: %s, missing or different support: %s%s" % (
        len(names), len(gov), ", ".join(added) or "none", ", ".join(bad) or "none",
        "; A NEW TOWN STANDS BEFORE OLD ONES: the save has no names, so support put back by position goes to the wrong towns" if moved else "")


def kinds_text(now, base):
    """Sites by kind, with the differences from the baseline -> (text, kinds with fewer sites than it). Controls (Antistasi's own random roadblocks) may differ."""
    out, fewer = [], []
    for kind, n in now:
        was = base.get(kind, n); out.append("%d %s%s" % (n, kind, "" if n == was else " (%s %+d)" % ("baseline" if n > was or kind == "controls" else "FEWER THAN THE BASELINE,", n - was)))
        if n < was and kind != "controls": fewer.append(kind)
    return "%d: %s" % (sum(n for _, n in now), ", ".join(out)), fewer


def frame_text(run, base):
    def show(r):
        if "fps" not in r: return "unavailable"
        if "lowest" not in r: return "%.1f (single reading)" % r["fps"]
        return "%.1f average, %.1f lowest, %d to %d units%s" % (
            r["fps"], r["lowest"], r["initial"], r["units"], "" if r["settled"] else " (did not settle)")
    different = base.get("units") and abs(run["units"] - base["units"]) > base["units"] * 0.1
    return "frames/s %s (baseline %s)%s" % (show(run), show(base), ", unit counts differ by over 10%" if different else "")


def s_campaign(a=()):
    """campaign: (live profile) load the copy of the live save; towns, support, money and headless clients against the save"""
    st = state(); t0 = time.time()
    rows, _ = scen("campaign_start", [], 900)
    if rows[0][1] not in ("loading", "already running"): return verdict("campaign", False, rows[0][1])
    result = dict(scen("campaign_check", [900, st["hc"]], 1400)[0])
    if result["campaign"] == "not loaded": return verdict("campaign", False, "the campaign did not finish loading in 15 minutes")
    markers, unknown, money, saved_money, hcs, units, veh = result["campaign"]
    if rows[0][1] == "loading": st["load_s"] = round(time.time() - t0)
    frames = dict(zip(("fps", "lowest", "initial", "units", "settled"), result["frames"], strict=True))
    st.update(frames); json.dump(st, open(STATE, "w"))
    base = read_json(ROOT + "/baseline-live.json") or {}
    if not base.get("clean") or base.get("mods") != st["mods"]: base = {}
    order = base.get("towns") if st.get("override") or st.get("added") else None
    towns_ok, description = town_check(result["towns"], result["support"], order)
    count, new = all_errors()
    sites, fewer = kinds_text(result["kinds"], base.get("kinds", {}))
    ok = towns_ok and hcs >= st["hc"] and not new and not fewer
    verdict("campaign", ok, "loaded in %s s; %s; sites %s; new to the save: %s; "
            "rebel money %s (save %s); headless clients %d of %d; %d units, %d vehicles, %s; script errors: %d different, %d new"
            % (st.get("load_s", "?"), description, sites, ", ".join(unknown) or "none", money, saved_money,
               hcs, st["hc"], units, veh, frame_text(st, base), len(count), len(new)))
    if ok and not baseline_allowed(st):
        print("baseline unchanged: test overrides, added mods or missing clean load record")
    if ok and baseline_allowed(st):   # what later mod checks are compared with
        json.dump(dict(clean=True, mods=st["mods"], boot_s=st["boot_s"], load_s=st["load_s"], kinds=dict(result["kinds"]), **frames,
                       towns=[n for n, _ in result["towns"]], errors=sorted(count), warnings=warnings(), when=time.strftime("%F %T")),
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


def shp_lines(path):
    """The first part of every line in a shapefile: [[(x, y), ...], ...]."""
    import struct
    with open(path, "rb") as f: d = f.read()
    i, out = 100, []
    while i < len(d):
        size = struct.unpack(">i", d[i + 4:i + 8])[0] * 2; r = d[i + 8:i + 8 + size]; i += 8 + size
        if struct.unpack("<i", r[:4])[0] == 0: out.append([]); continue       # an empty record
        parts, points = struct.unpack("<2i", r[36:44]); at = 44 + 4 * parts
        out.append([struct.unpack("<2d", r[at + 16 * k:at + 16 * k + 16]) for k in range(points)])
    return out


def plan_mismatch(plan, build):
    """Is the plan's road list the end of the build's road file (the map's own roads come first, in map-grid offsets)? -> "" or what differs."""
    tail = build[-len(plan):] if plan else []
    if not plan or len(tail) < len(plan): return "%d roads against %d" % (len(plan), len(build))
    shift = [tail[0][0][k] - plan[0][0][k] for k in (0, 1)] if tail[0] else [0, 0]
    bad = [n for n, (p, b) in enumerate(zip(plan, tail)) if len(p) != len(b) or any(abs(y[k] - x[k] - shift[k]) > 0.5 for x, y in zip(p, b) for k in (0, 1))]
    return "%d of the plan's %d roads are not the build's" % (len(bad), len(plan)) if bad else ""


def judge_roads(rows, limit):
    """Check rows [id, points, not on a road, worst height error, steepest, trees, loose ends, objects, (worst point)] -> (ok, text)."""
    bad = [r[0] for r in rows if r[2] or r[5] or r[6] or r[7]]
    high = sorted((r for r in rows if r[3] > limit), key=lambda r: -r[3]); worst = max(rows, key=lambda r: r[3], default=None)
    text = "%d points on %d roads, worst height error %s; over %.2f m: %s; roads with another fault: %s" % (
        sum(r[1] for r in rows), len(rows), "%.2f m on %s%s" % (worst[3], worst[0], " at %s" % worst[8] if len(worst) > 8 else "") if worst else "unknown",
        limit, ", ".join("%s %.2f m" % (r[0], r[3]) for r in high) or "none", ", ".join(bad) or "none")
    return bool(rows) and not bad and not high, text


def s_roads(a=()):
    """roads [--max-height-error M]: (map profile) this mod's roads: ground (fails over M, default 0.5 m), loose ends, trees, things standing in the roadway (the configured check command). With roads_plan set it first refuses a plan that is not the one of the build on the bed"""
    if not C["roads"]: sys.exit("roads is not set up: configure roads in bed.toml")
    st = state() or sys.exit("the test bed is not up: test/bed.py up map"); build = st.get("build") or dict(dir="no build", hash="")
    plan = os.path.expandvars(os.path.expanduser(C["roads_plan"])); shp = ROOT + "/mod_roads/data/roads.shp"
    what = "build %s (%s)" % (build["dir"], build["hash"][:12])
    if plan:
        with open(plan) as f: wrong = plan_mismatch([r["points"] for r in json.load(f)["roads"]], shp_lines(shp) if os.path.exists(shp) else [])
        if wrong: return verdict("roads", False, "the plan checked is not the plan of the build on the bed: %s. Plan %s, %s" % (wrong, plan, what))
    env = dict(os.environ, CHR_BED_BUILD_DIR="%s%s/%s/addons" % (M, "/mods" if st["profile"] == "live" else "", C["mod_folder"]), CHR_BED_BUILD_HASH=build["hash"], CHR_BED_ROADS=shp)
    out = sh(*C["roads"], check=True, env=env).stdout
    rows = [json.loads(l[5:]) for l in out.split("\n") if l.startswith("road|")]
    ok, text = judge_roads(rows, float(opt(a, "--max-height-error", 0.5)))
    return verdict("roads", ok, "%s. Plan %s, %s" % (text, plan or "not compared (roads_plan is not set)", what), rows=rows)


def s_routes(a):
    """routes PLACE PLACE [PLACE ...] [--snap M] [--behaviour B ...] [--max-off M]: the route the game plans for a car between every two of the places, each way, without driving: metres off the road. Fails on a stretch off the road longer than M (default 60) for SAFE or AWARE. PLACE: X Y, a marker or a town, moved to the nearest road when that is within --snap (default 30 m, 0: not moved)"""
    modes = [m.upper() for m in opt(a, "--behaviour", many=True)] or ["SAFE", "AWARE", "COMBAT"]; limit = float(opt(a, "--max-off", 60)); by, checks = {}, []
    spots = places(a); legs = [(p, q) for p in spots for q in spots if p != q]
    rows = rows_of(scen("routes", [[[p[1], q[1]] for p, q in legs], modes], 60 + 20 * len(legs) * len(modes))[0], "route")
    for (p, q), (_, _, mode, length, off, worst, thin) in zip([l for l in legs for _ in modes], rows, strict=True):
        text = "%d m, %d m more than 20 m from a road, longest stretch %d m" % (length, off, worst) if thin else "the game found no route"
        if p[0][0].isalpha() or q[0][0].isalpha(): text += " (%d,%d to %d,%d)" % (*p[1], *q[1])
        checks.append(dict(ok=bool(thin) and (worst <= limit or mode not in ("SAFE", "AWARE")), mode=mode, length=length, off=off, worst=worst, **{"from": p[0], "to": q[0]}))
        verdict("route %s to %s %s" % (p[0], q[0], mode), text=text, **checks[-1])
        by.setdefault(mode, []).append(("%s>%s" % (p[0], q[0]), [[0, x, y, 0, 0, on, 0] for x, y, on in thin]))
    print(summary("routes", checks))
    for mode, traces in by.items(): draw_traces(traces, "routes-" + mode, "planned routes, " + mode)
    return all(c["ok"] for c in checks)


def read_points(path, least=2):
    """Points from a file -> [[x, y] or [x, y, height], ...]: a JSON list, or text with one point per line (spaces or commas, # comments)."""
    with open(path) as f: text = f.read()
    try: raw = json.loads(text)
    except ValueError: raw = [re.split(r"[\s,]+", l.split("#")[0].strip()) for l in text.splitlines() if l.split("#")[0].strip()]
    try: out = [[float(v) for v in p] for p in raw]
    except (TypeError, ValueError): sys.exit(path + ": not a list of points")
    if not out or any(not least <= len(p) <= 3 for p in out): sys.exit("%s: every point needs %s" % (path, "x y height" if least == 3 else "x y"))
    return out


def compare_ground(points, heights, tol):
    """Heights of a file against the server's -> (ok, text, the ten worst [difference, x, y, file, server])."""
    diff = sorted(([round(abs(z - h), 3), x, y, z, h] for (x, y, z), h in zip(points, heights, strict=True)), reverse=True); worst = diff[0]
    return worst[0] <= tol, "%d points, worst difference %.2f m at %g,%g (file %.2f, server %.2f), mean %.3f m, over %g m: %d" % (
        len(diff), *worst, sum(d[0] for d in diff) / len(diff), tol, sum(d[0] > tol for d in diff)), diff[:10]


def s_ground(a):
    """ground FILE [--tol 0.1] [--sample N [--seed S]]: heights in a file (x y height) against the server's terrain"""
    import random
    points = read_points(a[0], 3); n = int(opt(a, "--sample", 0))
    if 0 < n < len(points):
        seed = int(opt(a, "--seed", secrets.randbelow(10 ** 6))); print("sample of %d, --seed %d" % (n, seed)); points = random.Random(seed).sample(points, n)
    heights = []
    for i in range(0, len(points), 5000): heights += [h for r in rows_of(scen("ground", [p[:2] for p in points[i:i + 5000]], 120)[0], "z") for h in r]
    ok, text, worst = compare_ground(points, heights, float(opt(a, "--tol", 0.1)))
    return verdict("ground", ok, text, worst=worst)


def join_rows(rows, count):
    """[[number, row], ...] in any order -> the rows in order; every one must be there."""
    got = {n: r for n, r in rows}; lost = [n for n in range(count) if n not in got]
    if lost or len(rows) != count: sys.exit("%d of %d rows came back, missing: %s" % (len(rows), count, lost[:10]))
    return [got[n] for n in range(count)]


def survey(a):
    """The ground of a window as the server has it now, into a JSON file."""
    path = opt(a, "--json") or sys.exit("survey X Y HALF --json FILE"); x, y, half = map(float, a[:3]); st = state()
    rows = scen("survey", [x, y, half, float(opt(a, "--grid", 0)), "--objects" in a, "--roads" in a], 900)[0]; (x0, y0, step, n, cell), = rows_of(rows, "grid")
    data = dict(x0=x0, y0=y0, step=step, cell=cell, profile=st["profile"], mods=st["mods"], when=time.strftime("%F %T"), heights=join_rows(rows_of(rows, "h"), n))
    if st.get("build"): print("the heights include the changes of the mod under test (bed.py up %s --no-mod leaves it out)" % st["profile"])
    for key, tag, flag in ("objects", "o", "--objects"), ("roads", "r", "--roads"):
        if flag in a: data[key] = [v for r in rows_of(rows, tag) for v in r]
    with open(path, "w") as f: json.dump(data, f)
    print("%s: %d x %d heights, %g m apart%s" % (path, n, n, step, "".join(", %d %s" % (len(data[k]), k) for k in ("objects", "roads") if k in data)))


def not_ours(things, ignore, mine):
    """What stands there, without clutter (--ignore) and the caller's own (--mine: start of the class, model or variable name)."""
    return [t for t in things if not like(t[1], ignore) and not (mine and (t[1].startswith(mine) or t[3].startswith(mine)))]


def s_onground(a):
    """onground FILE [--within 2] [--ignore CLASS,...] [--mine PREFIX]: objects and roads (the map's and anyone's) within so many metres of the points in a file; fails when there are any"""
    points = [p[:2] for p in read_points(a[0])]; found = {}
    for i in range(0, len(points), 2000):
        for r in rows_of(scen("onground", [points[i:i + 2000], float(opt(a, "--within", 2))], 600)[0], "thing"):
            for t in r: found[json.dumps(t)] = t
    left = not_ours(list(found.values()), listed(opt(a, "--ignore")), opt(a, "--mine"))
    return verdict("onground", not left, "%d points, %d things on them (%d more left out)%s" % (
        len(points), len(left), len(found) - len(left), "".join("; %s %s at %.1f,%.1f%s" % (*t[:2], *t[2][:2], " (%s)" % t[3] if t[3] else "") for t in left[:10])), things=left[:200])


def rays(mode, frm, at, how):
    """One picture from rays -> (width, height, rows of [distance dm, light, thing], things [name, kind], seconds)."""
    rows = scen("rays", [mode, frm, at, how], 900)[0]; (w, h), = rows_of(rows, "size")
    return w, h, join_rows(rows_of(rows, "p"), h), rows_of(rows, "things")[0], rows_of(rows, "took")[0]


LOOKS = (("flag", (40, 90, 220)), ("^[tbcd]_|^b_|tree|bush|ficus|grass", (62, 98, 46)), ("rock|cliff|boulder", (118, 112, 104)),
         ("cargo_(tower|patrol|house)", (122, 92, 56)), ("fortress|castle|cobble|pier|canal|stone", (150, 137, 115)), ("road|asphalt|sidewalk", (92, 92, 96)))


def natural(name, kind):
    """A colour a person would expect for a thing, None for one its name says nothing about."""
    return next((c for k, c in LOOKS if "object" in kind and re.search(k, name, re.I)), None)


def paint(w, h, pixels, things, by_thing, path):
    """Rays -> a PNG. Colour by kind (look) or by what was hit (topdown), light by the slope of the surface and the distance."""
    import colorsys, zlib
    Image, _ = pillow()
    if not Image: return
    kinds = {"sky": (150, 185, 220), "ground": (125, 135, 85), "water": (50, 95, 150), "map object": (190, 180, 165), "added object": (215, 120, 60), "person": (235, 45, 35)}
    colour = [tuple(int(255 * v) for v in colorsys.hsv_to_rgb(zlib.crc32(n.encode()) % 360 / 360, 0.6, 0.95)) if by_thing and "object" in k else natural(n, k) or kinds[k] for n, k in things]
    img = Image.new("RGB", (w, h))
    for y, row in enumerate(pixels):
        for x, (dm, light, t) in enumerate(row):
            f = 1 if things[t][1] == "sky" else light / 99 * (1 if by_thing else max(0.35, 1 - dm / 15000)); img.putpixel((x, y), tuple(int(c * f) for c in colour[t]))
    img.resize((w * max(1, 960 // w), h * max(1, 960 // w)), 0).save(path); picture(path, "rays")


def s_look(a):
    """look X Y Z --at X Y Z [--fov 70] [--size 160x90] [--out FILE.png]: a rough picture (shapes, no textures) from one point to another, heights above sea level; people are red, flags blue, trees green, other added objects orange. topdown is the same from straight above"""
    w, h = (int(v) for v in opt(a, "--size", "160x90").split("x")); path = opt(a, "--out") or "%s/look-%s.png" % (state()["run"], time.strftime("%H%M%S"))
    at = [float(v) for v in opt(a, "--at", many=True)]
    if len(at) != 3: sys.exit("--at needs X Y Z")
    w, h, pixels, things, took = rays("eye", [float(v) for v in a[:3]], at, [float(opt(a, "--fov", 70)), w, h]); paint(w, h, pixels, things, False, path)
    from collections import Counter
    seen = Counter(t for row in pixels for _, _, t in row)
    return verdict("look", True, "%d rays in %.1f s; seen: %s" % (w * h, took, ", ".join("%s (%s) %d" % (*things[t], n) for t, n in seen.most_common(8))))


def top_faults(points, forbid, allow, cover):
    """Points [(x, y, thing)] -> the faults: a forbidden thing, one that is not allowed, or not covered by the wanted one."""
    return [p for p in points if like(p[2], forbid) or (allow and p[2] not in ("ground", "water") and not like(p[2], allow)) or (cover and not like(p[2], cover))]


def inside(x, y, outline):
    hit = False
    for (x1, y1), (x2, y2) in zip(outline, outline[1:] + outline[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1: hit = not hit
    return hit


def s_topdown(a):
    """topdown X Y R [--step 1] [--forbid CLASS,...] [--allow CLASS,...] [--cover CLASS,... [--outline FILE]]: what is hit first from straight above. Fails on a forbidden thing, on one that is not allowed, or on a point (inside the outline, else the window) not covered by --cover"""
    from collections import Counter
    x, y, r = map(float, a[:3]); step = float(opt(a, "--step", 1)); edge = [p[:2] for p in read_points(opt(a, "--outline"))] if "--outline" in a else None
    w, h, pixels, things, took = rays("top", [x, y], [r, r], [step]); names = [n for n, _ in things]
    points = [(round(x - r + i * step, 2), round(y + r - j * step, 2), names[t]) for j, row in enumerate(pixels) for i, (_, _, t) in enumerate(row)]
    forbid, allow, cover = (listed(opt(a, o)) for o in ("--forbid", "--allow", "--cover"))
    bad = top_faults(points, forbid, allow, []) + top_faults([p for p in points if not edge or inside(p[0], p[1], edge)], [], [], cover)
    paint(w, h, pixels, things, True, "%s/topdown-%s.png" % (state()["run"], time.strftime("%H%M%S")))
    return verdict("topdown", not bad, "%d rays in %.1f s: %s; faults: %d%s" % (len(points), took, ", ".join("%s %d" % n for n in Counter(p[2] for p in points).most_common(12)),
                   len(bad), "".join("; %s at %g,%g" % (p[2], *p[:2]) for p in bad[:10])), faults=bad[:500])


def furniture_verdict(n, pieces, houses):
    """-> (ok, text, the pieces at fault, the places taken)"""
    from collections import Counter
    c = Counter(p[1] for p in pieces); bad = [p for p in pieces if p[1] in ("missing", "off")]; taken = [[h[0], h[1]] + t for h in houses for t in h[3]]
    return (len(pieces) == n and not bad and not taken, "%d pieces: %d standing, %d hung, %d missing, %d not on a surface; %d buildings around with %d places for men, %d taken%s%s" % (
        len(pieces), c["standing"], c["hung"], c["missing"], c["off"], len(houses), sum(h[2] for h in houses), len(taken),
        "".join("; %s %s %s (gap %s m)" % (p[0], p[2], p[1], p[3]) for p in bad[:8]), "".join("; place %s of %s holds %s" % (t[2], t[0], t[3]) for t in taken[:8])), bad, taken)


def s_furniture(a):
    """furniture FILE [--tol 0.06] [--keep] [--built VARIABLE]: builds the pieces of a file (interiors/tools/furnish.py emit) in their buildings and looks: is each one there, does each standing one touch a surface, is every place for men in the buildings around still free. --keep leaves them standing, for look. --built: make nothing, look at the last objects of the list in that mission variable, where the mod under test has built the file"""
    with open(a[0]) as f: d = json.load(f)
    out = scen("furniture", [[r[:11] for r in d["rows"]], d.get("hung", []), float(opt(a, "--tol", .06)), "--keep" in a, opt(a, "--built", ""), d.get("dip", [])], 600)[0]
    ok, text, bad, taken = furniture_verdict(len(d["rows"]), [p for r in rows_of(out, "piece") for p in r], rows_of(out, "house"))
    return verdict("furniture", ok, text, pieces=bad[:200], taken=taken[:100])


def class_table(rows):
    return "\n".join("  ".join((("found  " if ok else "MISSING"), name, where, addon)).rstrip() for name, ok, where, addon in rows)


def check_classes(path, profile="live"):
    """modcheck --classes: does each class or model exist? On the bed that is up, else on a server of its own with the profile's mods."""
    with open(path) as f: names = json.load(f)
    if not isinstance(names, list) or not names or not all(isinstance(n, str) and n for n in names): sys.exit(path + ": a JSON list of class names and model paths")
    ours = not running()
    if ours: up(profile)
    try:
        rows = rows_of(scen("classes", names, 300)[0], "class"); table = class_table(rows); print(table); lost = [r[0] for r in rows if not r[1]]
        with open(state()["run"] + "/classes.txt", "w") as f: f.write(table + "\n")
        return verdict("classes", len(rows) == len(names) and not lost, "%d names, missing: %s" % (len(names), ", ".join(lost) or "none"))
    finally:
        if ours: down("class check done")


def standin_text(rows, new):
    """Rows [seconds, [[side, men, groups], ...], vehicles, frames/s, place] -> the most that was there, and the frame rate."""
    most = [max((r[1][i] for r in rows), key=lambda v: v[1]) for i in range(len(rows[0][1]))]; fps = [r[3] for r in rows]
    return "within 500 m at most: %s, %d vehicles; frames/s %.1f average, %.1f lowest; new script errors: %d" % (
        ", ".join("%s %d men in %d groups" % tuple(m) for m in most if m[1]) or "nobody", max(r[2] for r in rows), sum(fps) / len(fps), min(fps), len(new))


def s_standin(a):
    """standin X Y [--minutes 3] [--side rebels|west|east|independent|civilian] [--move X Y] [--list NAME]: a stand-in player at a place; what appears round it, every 15 s. --list: also put it in an addon's own global list of players. Fails only on new script errors"""
    side = opt(a, "--side", "rebels"); to = [float(v) for v in opt(a, "--move", many=True)]; seconds = round(60 * float(opt(a, "--minutes", 3)))
    if side not in ("rebels", "west", "east", "independent", "civilian"): sys.exit("--side: rebels, west, east, independent or civilian")
    if len(to) not in (0, 2): sys.exit("--move needs X Y")
    rows, new = scen("standin", [[float(v) for v in a[:2]], seconds, "" if side == "rebels" else side, to, opt(a, "--list", "")], seconds + 120)
    at = rows_of(rows, "at"); (gone, as_side), = rows_of(rows, "gone")
    for r in at: print("  %4d s  %s  vehicles %d  %.1f frames/s" % (r[0], "  ".join("%s %d/%d" % tuple(v) for v in r[1]), r[2], r[3]))
    return verdict("standin", not new and gone, "side %s; %s%s" % (as_side, standin_text(at, new), "" if gone else "; THE STAND-IN IS STILL THERE"), samples=at)


def judge_steer(why, trace, line, max_damage, floor_tol):
    """A steered run -> (ok, text). trace [s, x, y, height, km/h, road, damage, surface, object]; line: points with heights where they were given, else None."""
    ok = why == "arrived"; top, hurt = max((t[4] for t in trace), default=0), max((t[6] for t in trace), default=0)
    text = "%s after %d s, top speed %d km/h, damage %.2f" % (why, trace[-1][0] if trace else 0, top, hurt)
    if hurt > 0: text += " (first at %g,%g)" % tuple(next(t for t in trace if t[6] > 0)[1:3])
    if hurt >= max_damage: ok = False
    if line and trace:
        low = min(((t[3] - near_height(t[1], t[2], line), t) for t in trace), key=lambda v: v[0]); text += ", lowest %.2f m against the line at %g,%g on %s" % (low[0], *low[1][1:3], low[1][8])
        if low[0] < -floor_tol: ok = False
    return ok, text


def near_height(x, y, line):
    """Height of a line [[x, y, z], ...] beside a point."""
    best = None
    for (x1, y1, z1), (x2, y2, z2) in zip(line, line[1:]):
        dx, dy = x2 - x1, y2 - y1; t = min(1, max(0, ((x - x1) * dx + (y - y1) * dy) / ((dx * dx + dy * dy) or 1)))
        d = (x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2
        if best is None or d < best[0]: best = (d, z1 + t * (z2 - z1))
    return best[1]


def s_steer(a):
    """steer X1 Y1 X2 Y2 [X3 Y3 ...] | --file FILE [--class C ...] [--speed 40] [--one-way] [--floor-tol 1.0] [--max-damage 0.05]: can a vehicle be driven along this very line (no route planner)? Points with heights in the file are above sea level; below them by more than --floor-tol fails"""
    if "--file" in a: points = read_points(opt(a, "--file"))
    else: v = [float(x) for x in a[:next((i for i, x in enumerate(a) if x.startswith("--")), len(a))]]; points = [list(p) for p in zip(v[::2], v[1::2], strict=True)]
    if len(points) < 2: sys.exit("give at least two points")
    classes = opt(a, "--class", many=True) or ["C_Offroad_01_F", "B_Truck_01_transport_F"]; speed = float(opt(a, "--speed", 40)); good, traces = True, []
    length = sum(((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2) ** 0.5 for p, q in zip(points, points[1:])); limit = 60 + length / speed * 3.6 * 2
    for c in classes:
        for way, line in [("there", points)] + ([] if "--one-way" in a else [("back", points[::-1])]):
            rows = scen("steer", [line, c, speed, limit], int(limit + 60))[0]; (why, secs, _, _, _, full), = rows_of(rows, "steer"); tr = [t for r in rows_of(rows, "trace") for t in r]
            ok, text = judge_steer(why, tr, full if all(len(p) > 2 for p in points) else None, float(opt(a, "--max-damage", 0.05)), float(opt(a, "--floor-tol", 1)))
            good &= verdict("steer %s %s" % (c, way), ok, text, trace=tr); traces.append(("%s %s" % (c, way), tr))
    draw_traces(traces, "steer", "steered, no planner"); return good


def s_walk(a):
    """walk X1 Y1 X2 Y2 [--z1 H --z2 H] [--limit S] [--one-way] [--behaviour CARELESS|SAFE|AWARE] [--trace]: a soldier stands where he was put, then walks there (and back). Heights above sea level; needed indoors. --trace: four rows a second with what is under his feet"""
    x1, y1, x2, y2 = map(float, a[:4]); p, q = ([x, y] + ([float(opt(a, z))] if z in a else []) for x, y, z in ((x1, y1, "--z1"), (x2, y2, "--z2")))
    mode = opt(a, "--behaviour", "CARELESS").upper(); limit = int(opt(a, "--limit", 60 + ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 / 1.5)); good, traces = True, []
    if mode not in ("CARELESS", "SAFE", "AWARE"): sys.exit("--behaviour: CARELESS, SAFE or AWARE")
    for way, frm, to in [("there", p, q)] + ([] if "--one-way" in a else [("back", q, p)]):
        rows = scen("walk", [frm, to, limit, mode, 0.25 if "--trace" in a else 2], limit + 90)[0]; tr = [t for r in rows_of(rows, "trace") for t in r]
        for name, ok, text in walk_verdicts(rows_of(rows, "stand")[0], rows_of(rows, "walk")[0]): good &= verdict("%s %s" % (name, way), ok, text, **(dict(trace=tr) if name == "walk" else {}))
        if "--trace" in a:
            on = None
            for t in tr:
                if t[9] != on: on = t[9]; print("    %6.2f s  %.1f,%.1f  height %.2f, %.2f above the terrain, on %s" % (*t[:4], t[7], on))
        traces.append(("walk " + way, tr))
    draw_traces(traces, "walk", "on foot"); return good


def walk_verdicts(stand, walk):
    at, dz, off, alive, touching, on, house = stand; arrived, secs, far, closest, end, moved, sea = walk
    yield "stand", alive and abs(dz) <= 1 and off <= 1, "%+.2f m in height and %.2f m sideways from where he was put, on %s%s%s" % (dz, off, on, ", in " + house if house else "", "" if alive else ", DEAD")
    yield "walk", arrived, ("arrived after %d s (%d m)" % (secs, far) if arrived else "%s; closest %.1f m from the end, stopped at %g,%g height %g after %d s%s" % (
        "never moved" if moved < 2 else "did not arrive", closest, *end, secs, ", in the water" if sea else ""))


def judge_drop(ways, floor):
    """[[way, height, above terrain, on, moved, over, metres above], ...] -> (ok, text)."""
    hs = [w[1] for w in ways]; ok = all(abs(h - floor) <= 0.3 for h in hs) if floor is not None else max(hs) - min(hs) <= 0.3
    return ok, "; ".join("%s: height %.2f (%.2f above the terrain) on %s, moved %.1f m%s" % (*w[:5], ", under %s %.1f m up" % (w[5], w[6]) if w[5] else "") for w in ways)


def s_drop(a):
    """drop X Y [X Y ...] [--floor H]: where a soldier lands when a script creates or moves him "on the ground" there, four ways; passes when all agree within 0.3 m, or with --floor (above sea level) all end on that floor"""
    spots = read_places(a); floor = float(opt(a, "--floor")) if "--floor" in a else None; good = True
    if not spots or any(isinstance(p, str) for p in spots): sys.exit("drop X Y [X Y ...]")
    for place, ground, ways in rows_of(scen("drop", spots, 60 + 15 * len(spots))[0], "drop"):
        ok, text = judge_drop(ways, floor); good &= verdict("drop %g,%g" % tuple(place), ok, "terrain %.2f; %s" % (ground, text), ways=ways)
    return good


def judge_door(profile, widths, across, min_width, max_step):
    """Floor every 0.1 m (cm, or "x" for a hole), [[along, left, right], ...] m, things across the line -> (ok, text)."""
    hole = [i for i, v in enumerate(profile) if v == "x"]; step = max([abs(p - q) / 100 for p, q in zip(profile, profile[1:]) if "x" not in (p, q)] or [0])
    narrow = min(widths, key=lambda w: w[1] + w[2]); width = narrow[1] + narrow[2]
    text = "free width %.2f m (at %.1f m along), largest step %.2f m" % (width, narrow[0], step)
    if hole: text += "; NO FLOOR from %.1f m along" % (hole[0] / 10)
    if across: text += "; in the way: " + ", ".join("%s at %.1f m up" % (n, z) for z, n in across)
    return not hole and not across and width >= min_width and step <= max_step, text


def s_doors(a):
    """doors --door X1 Y1 X2 Y2 [--door ...] [--z H] [--min-width 1.0] [--max-step 0.15]: the way through doorways, a point on each side: floor, steps, free width, anything across. Doors are opened while measuring"""
    doors = [[float(v) for v in d] for d in groups(a, "--door")]; good = True
    if not doors or any(len(d) != 4 for d in doors): sys.exit("--door needs X1 Y1 X2 Y2, a point on each side")
    rows = scen("doors", [doors, float(opt(a, "--z")) if "--z" in a else False], 60 + 5 * len(doors))[0]
    for line, z, profile, widths, across in rows_of(rows, "door"):
        ok, text = judge_door(profile, widths, across, float(opt(a, "--min-width", 1)), float(opt(a, "--max-step", 0.15))); good &= verdict("door %g,%g to %g,%g" % tuple(line), ok, "floor at %.2f; %s" % (z, text))
    return good


def groups(a, name):
    """Every use of an option that may be given more than once, each with its own values."""
    out = []
    for i, v in enumerate(a):
        if v == name: out.append([]); j = i + 1
        else: continue
        while j < len(a) and not a[j].startswith("--"): out[-1].append(a[j]); j += 1
    return out


def s_ladder(a):
    """ladder X Y [--z H]: every ladder end within 5 m, climbed up and down by a soldier; passes when he ends within 1.5 m of the far end's height, on his feet, inside 40 s"""
    rows = scen("ladder", [*(float(v) for v in a[:2]), float(opt(a, "--z")) if "--z" in a else False], 600)[0]; good = True
    if not rows_of(rows, "ladder"): return verdict("ladder", False, "no object with a ladder end within 5 m")
    for cls, n, way, secs, at, to, dz, on, stands, anim in rows_of(rows, "ladder"):
        good &= verdict("ladder %s %d %s" % (cls, n, way[6:].lower()), abs(dz) <= 1.5 and not on and stands and secs < 40, "%d s, ended at %s, %+.2f m from the far end%s%s" % (
            secs, at, dz, ", STILL ON THE LADDER" if on else "", "" if stands else ", not standing on anything"))
    return good


def openings(floor, walls, x0, y0, step, at):
    """Doorways of a piece: stretches of its floor's outline with no wall -> [{from, to, width, direction}] in the piece's own frame.
    floor: rows of heights (cm) or ""; walls: set of (column, row) with a wall 1 m up; at: the commonest floor height, m."""
    ny, nx = len(floor), len(floor[0]); is_floor = lambda i, j: 0 <= i < nx and 0 <= j < ny and floor[j][i] != "" and abs(floor[j][i] / 100 - at) < 0.5
    out = []
    for name, dx, dy in ("north", 0, 1), ("south", 0, -1), ("east", 1, 0), ("west", -1, 0):
        edge = set()
        for j in range(ny):
            for i in range(nx):
                # floor ends here, and no wall within 0.4 m inside or outside of the edge
                reach = range(-round(0.4 / step), round(0.4 / step) + 1)
                if is_floor(i, j) and not is_floor(i + dx, j + dy) and not any((i + k * dx, j + k * dy) in walls for k in reach): edge.add((i, j))
        while edge:
            i, j = min(edge); run = [(i, j)]; edge.remove((i, j))
            while (n := (run[-1][0] + abs(dy), run[-1][1] + abs(dx))) in edge: run.append(n); edge.remove(n)
            width = round(len(run) * step, 2)
            if width >= 0.6: out.append(dict(zip(("from", "to", "width", "direction"), ([round(x0 + run[0][0] * step, 2), round(y0 + run[0][1] * step, 2)], [round(x0 + run[-1][0] * step, 2), round(y0 + run[-1][1] * step, 2)], width, name))))
    return out


def scan(a):
    """Floor plans of object classes: one JSON (and picture) each."""
    names = a[:next((i for i, v in enumerate(a) if v.startswith("--")), len(a))]; out = opt(a, "--out") or sys.exit("scan CLASS [CLASS ...] --out DIR")
    os.makedirs(out, exist_ok=True); rows = scen("scan", [names, float(opt(a, "--grid", 0.2))], 120 * len(names))[0]
    for c in rows_of(rows, "nothing"): print(c + ": no such class, or it has no shape")
    for c, low, high, x0, y0, nx, ny, step, at, ceiling, ladders in rows_of(rows, "piece"):
        floor = join_rows([r[1:] for r in rows_of(rows, "floor") if r[0] == c], ny); walls = {tuple(w) for r in rows_of(rows, "walls") if r[0] == c for w in r[1]}
        doors = openings(floor, walls, x0, y0, step, at); path = "%s/%s" % (out, c)
        with open(path + ".json", "w") as f:
            json.dump(dict(name=c, box=[low, high], x0=x0, y0=y0, step=step, floor_height=at, ceiling=ceiling, ladders=ladders, openings=doors, walls=sorted(walls),
                           floor=[[None if v == "" else v / 100 for v in r] for r in floor]), f)
        print("%s: %.1f x %.1f m, floor at %.1f, %d openings: %s" % (c, high[0] - low[0], high[1] - low[1], at, len(doors), ", ".join("%s %.1f m" % (d["direction"], d["width"]) for d in doors) or "none"))
        Image, Draw = pillow()
        if not Image: continue
        img = Image.new("RGB", (nx, ny), (245, 245, 245)); k = max(2, 800 // max(nx, ny))
        for j, r in enumerate(floor):
            for i, v in enumerate(r):
                if v != "": g = int(max(90, min(230, 170 + (v / 100 - at) * 30))); img.putpixel((i, ny - 1 - j), (g, g, 160))
        for i, j in walls:
            if 0 <= i < nx and 0 <= j < ny: img.putpixel((i, ny - 1 - j), (40, 40, 40))
        img = img.resize((nx * k, ny * k), 0); d = Draw.Draw(img); px = lambda p: ((p[0] - x0) / step * k + k / 2, (ny - 1 - (p[1] - y0) / step) * k + k / 2)
        for n, o in enumerate(doors, 1): d.line([px(o["from"]), px(o["to"])], fill=(220, 60, 30), width=max(3, k // 2)); d.text(px(o["from"]), str(n), fill=(160, 0, 0))
        img.save(path + ".png")
    return bool(rows_of(rows, "piece"))


def find_way(cells, start, end, step=0.45, drop=3.0, head=1.8):
    """A way on foot over surfaces. cells: {(i, j): [(height m, walls 1 east + 2 north, thing), ...] lowest first}; start, end: ((i, j), height)
    -> (ok, way [(i, j, n)], reached, why). Neighbours join within step up and drop down, with head room, and no wall between them."""
    from collections import deque
    def room(c, n): s = cells[c]; return n + 1 >= len(s) or s[n + 1][0] - s[n][0] >= head
    def node(at):
        c, z = at; near = [(abs(s[0] - z), (*c, n)) for n, s in enumerate(cells.get(c, [])) if room(c, n)]
        return min(near)[1] if near else None
    first, last = node(start), node(end)
    if not first: return False, [], set(), "nothing to stand on at the start"
    came, todo, stops = {first: None}, deque([first]), {}
    while todo:
        i, j, n = here = todo.popleft(); z, walls, _ = cells[(i, j)][n]
        if here == last: break
        for di, dj in (1, 0), (-1, 0), (0, 1), (0, -1):
            c = (i + di, j + dj); side = cells.get(c)
            if not side: why = "the edge of the searched box" if side is None else "a gap: nothing to stand on"; stops.setdefault(here, why); continue
            best = min(range(len(side)), key=lambda m: abs(side[m][0] - z)); rise = side[best][0] - z; on = False
            for m, (zz, w2, _) in enumerate(side):
                if not -drop <= zz - z <= step or not room(c, m): continue
                wall = walls & (1 if di else 2) if di + dj > 0 else w2 & (1 if di else 2)
                if wall: stops[here] = "a wall (top surface behind it %.1f m up)" % (max(v[0] for v in side) - z); continue
                on = True
                if (*c, m) not in came: came[(*c, m)] = here; todo.append((*c, m))
            if not on and here not in stops: stops[here] = "no head room" if -drop <= rise <= step else "a step of %.2f m %s" % (abs(rise), "up" if rise > 0 else "down")
    if last in came:
        way = [last]
        while came[way[-1]]: way.append(came[way[-1]])
        return True, way[::-1], set(came), ""
    (li, lj), lz = end; i, j, n = min((c for c in came if c in stops), key=lambda c: (c[0] - li) ** 2 + (c[1] - lj) ** 2 + (cells[c[:2]][c[2]][0] - lz) ** 2, default=first)
    return False, [(i, j, n)], set(came), stops.get((i, j, n), "nothing beside it") + ("" if last else "; nothing to stand on at the end")


def s_walkable(a):
    """walkable X1 Y1 X2 Y2 [--z1 H --z2 H] [--step 0.45] [--drop 3] [--grid 0.5] [--margin 30]: is there a way on foot by the shape of the surfaces (terrain and objects)? No ladders, no doors opened, no test of width"""
    import math
    x1, y1, x2, y2 = map(float, a[:4]); g, margin = float(opt(a, "--grid", 0.5)), float(opt(a, "--margin", 30))
    x0, y0 = min(x1, x2) - margin, min(y1, y2) - margin; nx, ny = (math.ceil((abs(d) + 2 * margin) / g) + 1 for d in (x2 - x1, y2 - y1))
    if nx * ny > 250000: sys.exit("%d cells: a larger --grid or a smaller --margin" % (nx * ny))
    top = max([float(opt(a, z)) for z in ("--z1", "--z2") if z in a] or [0]) + 100
    ground = [h for r in rows_of(scen("ground", [[x1, y1], [x2, y2]], 60)[0], "z") for h in r]; top = max(top, max(ground) + 100)
    rows = scen("surfaces", [x0, y0, nx, ny, g, top], 900)[0]; things = rows_of(rows, "things")[0]
    cells = {(i, j): sorted((h / 100, w, t) for h, w, t in cell) for j, row in enumerate(join_rows(rows_of(rows, "s"), ny)) for i, cell in enumerate(row)}
    at = lambda x, y, z, n: ((round((x - x0) / g), round((y - y0) / g)), float(opt(a, z)) if z in a else ground[n]); start, end = at(x1, y1, "--z1", 0), at(x2, y2, "--z2", 1)
    ok, way, reached, why = find_way(cells, start, end, float(opt(a, "--step", 0.45)), float(opt(a, "--drop", 3)))
    pos = lambda n: (x0 + n[0] * g, y0 + n[1] * g, cells[n[:2]][n[2]][0]); spot = lambda n: "%.1f,%.1f height %.2f on %s" % (*pos(n), things[cells[n[:2]][n[2]][2]])
    if ok:
        dz = [(pos(q)[2] - pos(p)[2], p) for p, q in zip(way, way[1:])] or [(0, way[0])]; up_, down_ = max(dz), min(dz)
        text = "a way of %d m; largest step up %.2f m at %s; largest drop %.2f m at %s" % (g * (len(way) - 1), up_[0], spot(up_[1]), -down_[0], spot(down_[1]))
    elif not way: text = why
    else: text = "no way: gets to %.1f m from the end, at %s, where it stops at %s" % (math.dist(pos(way[0])[:2], (x2, y2)), spot(way[0]), why)
    draw_way(cells, nx, ny, reached, way, ok, start[0], end[0]); return verdict("walkable", ok, text)


def draw_way(cells, nx, ny, reached, way, ok, start, end):
    Image, Draw = pillow()
    if not Image: return
    zs = [s[-1][0] for s in cells.values() if s]; low, span = min(zs), (max(zs) - min(zs)) or 1; img = Image.new("RGB", (nx, ny), (60, 90, 140)); k = max(1, 900 // max(nx, ny))
    for (i, j), s in cells.items():
        if s: v = int(90 + 130 * (s[-1][0] - low) / span); img.putpixel((i, ny - 1 - j), (v, v, v))
    for i, j, _ in reached: v = img.getpixel((i, ny - 1 - j))[0]; img.putpixel((i, ny - 1 - j), (v // 2, v, v // 2))
    for i, j, _ in way if ok else []: img.putpixel((i, ny - 1 - j), (255, 220, 0))
    img = img.resize((nx * k, ny * k), 0); d = Draw.Draw(img); r = max(4, k * 2)
    for (i, j), c in [(start, (0, 160, 255)), (end, (255, 0, 200))] + ([] if ok or not way else [(way[0][:2], (255, 40, 0))]):
        x, y = i * k + k / 2, (ny - 1 - j) * k + k / 2; d.ellipse([x - r, y - r, x + r, y + r], outline=c, width=3)
    path = "%s/walkable-%s.png" % (state()["run"], time.strftime("%H%M%S")); img.save(path); picture(path, "walkable picture")


def judge_town(row):
    """One town's row -> (ok, text)."""
    town, data, destroyed, before, samples, left, limits = row; most = lambda i: max((x[i] for x in samples), default=0); low = min((x[5] for x in samples), default=0)
    none_wanted = destroyed or any(n == "globalCivilianMax" and v == 0 for n, v in limits)
    ok = (most(1) > 0 or most(3) > 0 or none_wanted) and low >= 0.8 * before and not left
    return ok, "data %s%s; at most %d civilians on foot (%d armed), %d civilian vehicles, others west/east/independent %s; frames/s %.1f before, %.1f lowest; left 60 s after: %s; limits: %s" % (
        data, ", DESTROYED" if destroyed else "", most(1), most(2), most(3), "/".join(str(max((x[4][i] for x in samples), default=0)) for i in range(3)), before, low,
        ", ".join("%s at %s (%s)" % (c, p[:2], s) for c, p, s in left[:10]) or "nothing", ", ".join("%s %s" % tuple(x) for x in limits))


def s_town(a):
    """town NAME ... [--seconds 120] [--list NAME]: a town as when a player comes near (campaign running): civilians, traffic, frame rate, and what is left 60 s after he is gone. --list: an addon's own global list of players, to which the stand-in is added"""
    names = a[:next((i for i, v in enumerate(a) if v.startswith("--")), len(a))]; seconds = int(opt(a, "--seconds", 120))
    rows, _ = campaign_rows("town", [names, seconds, opt(a, "--list", "")], (seconds + 90) * len(names) + 60); towns = rows_of(rows, "town")
    return bool(towns) and all([verdict("town " + r[0], *judge_town(r), samples=r[4]) for r in towns])


def s_fps(a):
    """fps [--minutes 2] [--at X Y] [--load N] [--against no-mod] [--min-ratio 0.9]: average frame rate; with --against no-mod also on the same profile without the mod under test, then the bed is put back as it was. --at: a stand-in there; --load: N walking civilians. Needs a headless client: without one the engine holds 30"""
    st = state() or sys.exit("the test bed is not up"); at = [float(v) for v in opt(a, "--at", many=True)]; args = [round(60 * float(opt(a, "--minutes", 2))), at, int(opt(a, "--load", 0))]; against = opt(a, "--against")
    if against not in (None, "no-mod"): sys.exit("--against: no-mod")
    if against and not st.get("start"): sys.exit("this bed was started by an older bed.py: start it again first")
    if against and st["start"]["mod"] == "none": sys.exit("the bed is already running without the mod under test")
    measure = lambda: rows_of(scen("fps", args, args[0] + 300)[0], "fps")[0]
    text = lambda r: "%.1f average, %.1f lowest, %d units" % tuple(r[:3]); mine = measure()
    if not against: return verdict("fps", True, text(mine) + cap_note([mine]))
    campaign = "load_s" in st
    def again(how):
        down("frame rate test"); up(**how)
        if campaign: s_campaign()
    try: again(dict(st["start"], mod="none")); other = measure()
    finally: again(st["start"])
    ratio = mine[0] / other[0]
    return verdict("fps", ratio >= float(opt(a, "--min-ratio", 0.9)), "with the mod %s; without %s; ratio %.2f%s" % (text(mine), text(other), ratio, cap_note([mine, other])))


def cap_note(rows):
    """Frame rates at the engine's limits say nothing about a mod's cost."""
    if any(r[0] > 28 and r[4] == 0 and r[0] < 32 for r in rows): return " (NOT A COMPARISON: with no client connected the engine holds 30; use --hc 1)"
    if all(r[0] > 48 for r in rows): return " (at the server's own limit of 50: --load N to get below it)"
    return ""


def marker_verdict(row, pairs):
    """One marker's row and the pair rows -> (ok, text)."""
    name, pos, size, direction, shape, a3size, lists, known, side, garrison, vehicles, flags, near = row
    inside_ = [b if a == name else a for a, b, _, ain, bin_, *_ in pairs if (a == name and bin_) or (b == name and ain)]
    text = "%g,%g %s %gx%g dir %d, size %d; in: %s; held by %s, %d in its garrison list, %d vehicle and %d flag places; near: %s" % (
        *pos[:2], shape.lower(), *size, direction, a3size, ", ".join(lists) or "no list", side, garrison, vehicles, flags, ", ".join("%s %d m %s" % tuple(n) for n in near))
    if near and near[0][2] != side: text += "; HELD BY ANOTHER SIDE THAN ITS NEAREST SITE"
    if not known: text += "; NOT IN markersX"
    if inside_: text += "; inside its area: the centre of " + ", ".join(inside_)
    return known and len(lists) == 1 and side not in ("UNKNOWN", "") and not inside_, text


def s_markers(a):
    """markers MARKER [MARKER ...] [--point NAME X Y ...]: how Antistasi sees sites (campaign running): lists, side, garrison, places, overlaps with each other, and which site a point belongs to"""
    marks = a[:next((i for i, v in enumerate(a) if v.startswith("--")), len(a))]; points = [[p[0], float(p[1]), float(p[2])] for p in groups(a, "--point") if len(p) == 3 or sys.exit("--point needs NAME X Y")]
    rows, _ = campaign_rows("markers", [marks, points], 120); good = True
    if rows_of(rows, "missing"): return verdict("markers", False, "this version of Antistasi has no " + ", ".join(rows_of(rows, "missing")[0]))
    print("spawn distances: %s m" % rows_of(rows, "spawn")[0]); pairs = rows_of(rows, "pair")
    for m in rows_of(rows, "unknown"): good &= verdict("marker " + m, False, "there is no such marker")
    for r in rows_of(rows, "marker"): good &= verdict("marker " + r[0], *marker_verdict(r, pairs))
    for p, q, far, pin, qin, pc, qc, wakes in pairs:
        print("  %s and %s: %d m apart%s; corners of the first in the second %d, of the second in the first %d; %s" % (
            p, q, far, "; A CENTRE LIES IN THE OTHER" if pin or qin else "", pc, qc, "spawn together" if wakes else "do not wake each other"))
    for n, at, any_, site, in_ in rows_of(rows, "point"): print("  point %s (%g,%g): nearest marker %s, nearest site %s, inside: %s" % (n, *at, any_, site, ", ".join(in_) or "none"))
    return good


def judge_landing(name, bad, n, deep, example):
    """Trees on a slope give a stray hit, so up to a quarter of the landings may look covered."""
    if not n: return False, "no empty place within 50 m to land on"
    return bad * 4 <= n, "%d of %d landings under something in dug-out ground%s" % (bad, n, ", up to %.0f m below it, e.g. at %g,%g" % (deep, *example) if bad else "")


def s_landing(a):
    """landing [MARKER ...]: where fast travel puts a player at a site (every site but roadblocks without names): fails when he lands on dug-out ground with a floor above him, as in a sewer. A base that is underground on purpose fails too"""
    rows = rows_of(campaign_rows("landing", a, 110)[0], "landing"); good = True
    for r in rows:
        ok, text = judge_landing(*r)
        if a or not ok: good &= verdict("landing " + r[0], ok, text)
    if not a: good &= verdict("landing", good, "%d sites checked" % len(rows))
    return good


SCENARIOS = {f.__name__[2:]: f for f in (s_drive, s_routes, s_steer, s_walk, s_walkable, s_doors, s_ladder, s_drop, s_ground, s_onground, s_look, s_topdown,
                                         s_site, s_town, s_markers, s_landing, s_standin, s_campaign, s_fps, s_soak, s_roads, s_furniture)}


@lifecycle
def fetch(ids):
    """Download Workshop items into the test copy only, with the server's own SteamCMD and its saved login."""
    if BIND: sys.exit("a download needs storage = \"overlay\" (bed.toml): the bind storage is read-only. The item is found in both")
    if containers().get(NAME) in ("running", "paused", "restarting"): sys.exit("bed.py down first")
    clear_containers()
    mount()
    try: return download(ids)
    finally: unmount()


def download(ids):
    env = sh("docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", LIVE).stdout   # never printed: it holds secrets
    user = next((l[11:] for l in env.split("\n") if l.startswith("STEAM_USER=")), "") or sys.exit("no STEAM_USER on the live server")
    r = subprocess.run(["docker", "run", "--rm", "--user", USER, "--tmpfs", "/tmp:rw,exec,size=100M", "--cpuset-cpus", CORES, "-e", "STEAM_USER",
                        "-v", M + ":/home/container", "-w", "/opt/arma3", *RUNTIME,
                        *(["-e", "FEX_APP_DATA_LOCATION=/tmp/fex-data/"] if C["entrypoint"] == "FEX" else []),
                        IMAGE, "/usr/bin/python3", "-c",
                        # every item, not only the ones asked for: SteamCMD also updates other items that have a new version, with their mixed-case names
                        "import os, workshop; workshop.download(%r); d = workshop.ARMA_DIR + '/' + workshop.WORKSHOP; [workshop.lowercase_dir(d + m) for m in os.listdir(d)]" % (list(ids),)],
                       env=dict(os.environ, STEAM_USER=user))
    sys.exit(r.returncode)


def modcheck(workshop, localmod, hc=0):
    """A mod before it goes live: the live copy without it (kept as the baseline) and with it, compared."""
    if running(): sys.exit("bed.py down first: the mod check starts its own test servers")
    live = mod_list(live_line(), "mod")
    # up("live") clears the previous mod and bridge overrides before either measurement.
    base_f = ROOT + "/baseline-live.json"; base = json.load(open(base_f)) if os.path.exists(base_f) else {}
    if not base.get("towns") or not base.get("clean") or base["mods"] != live:
        print("no baseline for the live server's present mod list: taking one first"); up("live", hc=hc)
        ok = s_campaign(); down("baseline")
        if not ok: sys.exit("the live copy does not pass without the mod: fix that first")
        base = json.load(open(base_f))
    up("live", workshop=workshop, localmod=localmod, hc=hc)
    ok = s_campaign(); st = state(); count, _ = all_errors()
    new_e = split_new([e for e in count if e not in base["errors"]], "live"); new_w = [w for w in warnings() if w not in base["warnings"]]
    missing = [w for w in new_w if re.search("requires addon|Missing addons", w)]
    fps = st.get("fps", 0)
    if "units" in st: print(frame_text(st, base))
    passed = ok and not new_e and not missing and "load_s" in st and fps >= 0.8 * base["fps"]
    good = verdict("modcheck", passed,
                   "%s. New script errors: %d. Missing dependencies: %d. Other new load warnings: %d. Start %d s (was %d), campaign load %s s (was %d), %s frames/s (was %s)."
                   % ("OK to add" if passed else "DO NOT ADD as it is",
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
    read = lambda f: [json.loads(l) for l in open(run_dir + "/" + f)] if os.path.exists(run_dir + "/" + f) else []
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
            h.append("<h2>%s, %s</h2><img alt='%s' src='data:image/png;base64,%s'>" % (e(v["name"].capitalize()), v["t"], e(v["name"]), base64.b64encode(open(v["picture"], "rb").read()).decode()))
    errs = sm.get("errors", {})
    h.append("<h2>Script errors</h2><p>%d different since the start, <b class=%s>%d new</b> (not on the known list of this profile).</p><table><tr><th>Count<th><th>Error</tr>" % (
        len(errs), "no" if sm.get("new") else "ok", len(sm.get("new", []))))
    for x, n in sorted(errs.items(), key=lambda i: (i[0] not in sm.get("new", []), -i[1])):
        h.append("<tr><td>%d<td class=%s>%s<td><code>%s</code></tr>" % (n, "no" if x in sm["new"] else "", "new" if x in sm["new"] else "known", e(x)))
    h.append("</table><h2>Commands</h2><table><tr><th>Time<th>Script<th>Outcome<th>Seconds<th>Frames/s before, after<th>Rows<th>New errors</tr>")
    for c in cmds:
        link = e(c["label"])
        if c.get("script"): link = '<a href="%s">%s</a>' % (e(c["script"]), link)
        if c.get("args") is not None: link += " " + e(json.dumps(c["args"]))
        if c.get("on", "server") != "server": link += " on " + e(c["on"])
        outcome = c.get("outcome", "no result" if c.get("result") is None else "ok")
        h.append("<tr><td>%s<td>%s<td class=%s>%s<td>%s<td>%s<td>%s<td class=%s>%d</tr>" % (c["t"], link, "no" if outcome != "ok" else "", e(outcome), c["seconds"], ", ".join("%.0f" % f for f in c["fps"]), c["rows"], "no" if c["new"] else "", len(c["new"])))
    h.append("</table><p>Full output of every command: <code>out.jsonl</code> in <code>%s</code>.</p></html>" % e(run_dir))
    open(run_dir + "/report.html", "w").write("\n".join(h))
    parent = os.path.dirname(os.path.normpath(run_dir))
    rows = []
    for d in sorted(os.listdir(parent), reverse=True):
        f = "%s/%s/verdicts.jsonl" % (parent, d)
        v = [x for x in (json.loads(l) for l in open(f)) if not x.get("picture")] if os.path.exists(f) else []
        if os.path.exists("%s/%s/report.html" % (parent, d)):
            rows.append("<tr><td><a href='%s/report.html'>%s</a><td>%d of %d checks passed</tr>" % (d, d, sum(1 for x in v if x["ok"]), len(v)))
    open(parent + "/index.html", "w").write("<!DOCTYPE html><meta charset=utf-8><title>Test runs</title><table>%s</table>" % "".join(rows))
    print("report:", run_dir + "/report.html"); return run_dir + "/report.html"


# ---------- self-test (no server)

def selftest():
    assert strip_comments('a = "x // y"; // c\nb = \'/* z */\'; /* d\n e */ c') == 'a = "x // y"; \nb = \'/* z */\'; \n c'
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
    # Offline cases
    assert settings(tomllib.loads('memory = "3g"'))["memory"] == "3g"
    try: settings({"profiles":{"map":{"typo": True}}})
    except SystemExit as e: assert "profiles.map.typo" in str(e)
    else: assert False
    times = {}; mark = timer(times, iter([1, 2.5, 4.5]).__next__)
    mark("a"); mark("b")
    assert times == {"a": 1.5, "b": 2}
    current = [["A", [1, 2]], ["New", [0, 0]], ["B", [3, 4]]]
    support = [[1, 3], [2, 4]]
    assert town_check(current, support, ["A", "B"])[0]
    assert "New" in town_check(current, support, ["A", "B"])[1]
    assert not town_check(current, support)[0]
    assert "STANDS BEFORE" in town_check([["A", [1, 2]], ["New", [3, 4]], ["B", [0, 0]]], support, ["A", "B"])[1]
    assert "STANDS BEFORE" not in town_check([["A", [1, 2]], ["B", [9, 9]], ["New", [0, 0]]], support, ["A", "B"])[1]
    assert not town_check(current, support, ["A", "C"])[0]
    assert not town_check(current, [[0, 3], [2, 4]], ["A", "B"])[0]
    frames = dict(fps=42, lowest=37, initial=100, units=112, settled=False)
    assert "did not settle" in frame_text(frames, {})
    assert "single reading" in frame_text(frames, {"fps": 42})
    assert "over 10%" in frame_text(frames, dict(frames, units=100))
    assert opt(["--behaviour", "SAFE", "--behaviour", "AWARE"], "--behaviour", many=True) == ["SAFE", "AWARE"]
    for args, name in [(["up", "map", "--idle", "1", "--idle", "2"], "--idle"),
                       (["scenario", "drive", "--limit"], "--limit"),
                       (["scenario", "routes", "--behavior", "SAFE"], "--behavior")]:
        try: validate_options(args)
        except SystemExit as e: assert name in str(e)
        else: assert False
    assert baseline_allowed(dict(load_s=4, override=False))
    assert not baseline_allowed(dict(load_s=4, override=True))
    assert not baseline_allowed(dict(load_s=4, override=False, added="mod"))
    assert not baseline_allowed(dict(load_s=4))
    assert all(valid_slot(x) for x in ("1", "7", "10", "101"))
    assert not any(valid_slot(x) for x in ("", "0", "01", "-1", "2a", "../x", "1.", "Ù¡"))
    assert clean_label("../x") == ".._x" and clean_label("a b") == "a_b" and len(clean_label("x"*80)) == 60
    assert parse_verdict('["test",true,"ok"]') == ("test", True, "ok")
    assert parse_verdict('["test",false,"bad"]') == ("test", False, "bad")
    for raw in ("bad", '["test","false","bad"]', "[]"):
        assert parse_verdict(raw) == ("malformed verdict", False, raw)
    with tempfile.TemporaryDirectory() as work:
        STATE = work + "/missing"
        for slot in ("test10", "test"):
            folder = work + "/" + slot + "/runs/20261216-140000-map"
            os.makedirs(folder)
            st = dict(started=time.time(), profile="map", idle=20, run=folder)
            json.dump(st, open(work + "/" + slot + "/bed.json", "w"))
            record_command(st, "x", "scripts/001-x.sqf", "7", time.time(), ["CHRT@7|1|0|1|a|x"], True, "timeout")
            assert records(folder, "commands")[0]["started"] and records(folder, "out")[0]["rows"] == [["a", "x"]]
        rows = list(slot_rows(work, [C["prefix"]], {C["prefix"]: "1GB"}))
        assert [(r["slot"], r["state"]) for r in rows] == [(1, "up"), (10, "STOPPED")]
        assert rows[0]["last"]["label"] == "x" and rows[0]["memory"] == "1GB"
        report_all(work)
        page = open(work + "/runs.html").read()
        for slot in ("test", "test10"):
            path = slot + "/runs/20261216-140000-map/report.html"
            assert path in page and "timeout" in open(work + "/" + path).read()

    with tempfile.TemporaryDirectory() as folder:
        path = folder + "/live.lock"
        take_live(path, lambda _: False)
        try: take_live(path, lambda _: True)
        except SystemExit: pass
        else: assert False
        release_live(path, "other")
        assert read_json(path)["slot"] == SLOT
        json.dump(dict(slot="old", container="gone"), open(path, "w"))
        take_live(path, lambda _: False)
        release_live(path, SLOT)
        assert not os.path.exists(path)
        step("dummy", lambda: None, folder)
        log = open(folder + "/steps.log").read().splitlines()
        assert len(log) == 2 and log[0].endswith("start") and log[1].endswith("end ok")
        open(folder + "/busy.0", "w").write("stale")
        info = findings(folder, "test", {"test-hc2":"exited", "test2":"running"}, {folder + "/merged"})
        assert info["mounted"] and info["stale"] == ["busy.0"] and list(info["containers"]) == ["test-hc2"]
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as folder:
        ROOT, STATE = folder, folder + "/bed.json"
        json.dump(dict(run="old"), open(STATE, "w"))
        module = sys.modules[__name__]
        with patch.object(module, "locked", lambda path, fn, *args: fn(*args)), patch.object(module, "containers", return_value={}), \
             patch.object(module, "running", return_value=False), patch.object(module, "mounted", return_value={M}), \
             patch.object(module, "sh", return_value=subprocess.CompletedProcess([], 1, stderr="busy")):
            try: down()
            except SystemExit as e: assert "busy" in str(e)
            else: assert False
            assert state()["run"] == "old"
    with patch.object(module, "BIND", True), patch.object(module, "mount", side_effect=AssertionError):
        try: fetch(["1"])
        except SystemExit as e: assert "overlay" in str(e)
        else: assert False
    # start options, scripts and logs
    assert mod_list('x -mod="a;b;" -serverMod="c;d" -port=1', "mod") == "a;b" and mod_list("x -mod=a;b -serverMod=c", "serverMod") == "c"
    srv, client = mod_args("m1;m2", "@chrt_pre", ["@chrt_s0", "@chrt_q"])
    assert srv == ["-mod=@chrt_pre;m1;m2", "-serverMod=@chrt_s0;@chrt_q"] and client == ["-mod=m1;m2"]
    assert mod_args("m") == (["-mod=m"], ["-mod=m"])
    assert pre_addon(None, []) == {} and "user.sqf" not in pre_addon(None, ["A"])
    assert stored_names(b"\0\x01ns_a_1\0STRING\0x\0NS_B\0ns\0other_ns_c\0", ["NS_"]) == ["ns_a_1", "ns_b"]
    with tempfile.TemporaryDirectory() as t:
        with open(t + "/p.sqf", "w") as f: f.write("X = 1;")
        files = pre_addon(t + "/p.sqf", ["A"])
        assert "preInit = 1" in files["config.cpp"] and files["user.sqf"] == "X = 1;" and '["A"]' in files["fn_pre.sqf"] and "isServer) then { call" in files["fn_pre.sqf"]
        assert newest(t).startswith("20")
        for n in "ab":
            with open(t + "/%s.pbo" % n, "w") as f: f.write(n)
        one = build_hash(t); os.rename(t + "/a.pbo", t + "/c.pbo"); assert len(one) == 64 and build_hash(t) != one
    assert unseen(["ready", "x"], ["is ready now"]) == ["x"]
    polls = [["CHRT@7|1|0|1|a|1", "CHRT@7|2|0|2|b|he"], ["CHRT@7|1|0|1|a|1", "CHRT@7|2|0|2|b|he", "CHRT@7|2|1|2|b|llo"], ["CHRT@7|3|0|1|c|3"]]
    seen, got = 0, []
    for lines in polls:
        for seq, tag, text in fresh(lines, "7", seen): seen = seq; got.append((tag, text))
    assert got == [("a", "1"), ("b", "hello"), ("c", "3")]
    assert natural("Flag_NATO_F", "added object") == (40, 90, 220) and natural("Land_Shed", "map object") is None and natural("ground", "ground") is None
    assert judge_landing("a", 3, 12, 8, [1, 2])[0] and not judge_landing("a", 4, 12, 35, [1, 2])[0] and not judge_landing("a", 0, 0, 0, [])[0]
    err = [" 1:00:00 Error in expression <e;", "private _a = _nope + 1;", "sleep 60;>", " 1:00:00   Error position: <_nope + 1;>", " 1:00:00   Error Undefined variable"]
    assert own_error(err, "private _b = 2; private _e;\nprivate _a =  _nope + 1;\n sleep 60; true") and not own_error(err, "private _a = 1;")
    assert run_args(None, ["4500", "-9.5", "outpost_1", "true"]) == [4500, -9.5, "outpost_1", True] and run_args('{"a":1}', None) == {"a": 1} and run_args(None, None) is None
    assert lint_text('private _a = [1, "x ""( "];\n// (\nif (_a isEqualTo []) then {\n\t_a = 2 /* { */\n} else { };\n') == []
    assert lint_text("private _a = [1, 2;\n")[0] == (1, "[ is never closed") and lint_text("a = {\n)")[0][0] == 2
    assert lint_text('a = "x')[0][1] == "string is never closed" and lint_text("/* x")[0][1] == "comment is never closed"
    assert lint_text("if (a) then { b }\nprivate _c = 1;") == [(2, "no semicolon before this line")] and lint_text("FIX_LINES()\nif (a) then { b };") == []
    road = ["lane", 10, 0, 0.3, 5, 0, 0, 0]
    assert judge_roads([road], 0.5)[0] and not judge_roads([], 0.5)[0] and not judge_roads([road[:2] + [1] + road[3:]], 0.5)[0]
    ok, text = judge_roads([road, ["track", 5, 0, 10.75, 5, 0, 0, 0]], 0.5); assert not ok and "10.75 m on track" in text and "over 0.50 m: track 10.75 m" in text
    plan, old = [[(1, 2), (3, 4)], [(5, 6), (7, 9)]], [(200000, 0), (200001, 1)]
    ours = [[(x + 200000, y) for x, y in r] for r in plan]
    assert plan_mismatch(plan, [old] + ours) == "" and "1 of the plan's 2" in plan_mismatch(plan, [old] + ours[:1] + [old])
    assert "2 roads against 1" == plan_mismatch(plan, ours[:1]) and plan_mismatch(plan, [old] + ours + [old])
    with tempfile.TemporaryDirectory() as t:
        with open(t + "/a", "w") as f: f.write("# x y h\n1, 2 3.5\n4 5 6  # end\n")
        with open(t + "/b", "w") as f: json.dump([[1, 2, 3.5], [4, 5, 6]], f)
        assert read_points(t + "/a", 3) == read_points(t + "/b", 3) == [[1, 2, 3.5], [4, 5, 6]]
    ok, text, worst = compare_ground([[1, 2, 3.5], [4, 5, 6]], [3.5, 5], 0.1); assert not ok and worst[0][:3] == [1, 4, 5] and "1.00 m at 4,5" in text
    assert compare_ground([[1, 2, 3.5]], [3.45], 0.1)[0]
    assert join_rows([[1, "b"], [0, "a"]], 2) == ["a", "b"]
    for rows in ([[0, "a"]], [[0, "a"], [0, "b"]]):
        try: join_rows(rows, 2)
        except SystemExit: pass
        else: assert False, "a hole in the rows was not noticed"
    things = [["object", "Land_Wall_F", [1, 2, 3], ""], ["map object", "t_tree.p3d", [1, 2, 3], ""], ["object", "Land_X", [1, 2, 3], "mine_4"]]
    assert not_ours(things, ["TREE"], "mine_") == things[:1] and not_ours(things, [], None) == things
    top = [(0, 0, "ground"), (1, 0, "Land_Roof_F"), (2, 0, "Crate_F")]
    assert top_faults(top, ["crate"], [], []) == top[2:] and top_faults(top, [], ["roof"], []) == top[2:] and top_faults(top, [], [], ["roof"]) == [top[0], top[2]]
    assert inside(1, 1, [[0, 0], [4, 0], [4, 4], [0, 4]]) and not inside(5, 1, [[0, 0], [4, 0], [4, 4], [0, 4]])
    assert class_table([["A", True, "CfgVehicles", "a3_x"], ["B", False, "", ""]]) == "found    A  CfgVehicles  a3_x\nMISSING  B"
    at = [[15, [["WEST", 4, 1], ["CIV", 0, 0]], 2, 40.0, [1, 1]], [30, [["WEST", 9, 2], ["CIV", 1, 1]], 1, 50.0, [1, 1]]]
    assert "WEST 9 men in 2 groups, CIV 1 men in 1 groups, 2 vehicles; frames/s 45.0 average, 40.0 lowest" in standin_text(at, [])
    line = [[0, 0, 10], [100, 0, 20]]; ride = [[t, x, 0, z, 40, True, d, z, "deck"] for t, x, z, d in ((1, 10, 11, 0), (2, 50, 15.1, 0), (3, 90, 19, 0.02))]
    assert judge_steer("arrived", ride, line, 0.05, 1)[0] and not judge_steer("time limit", ride, line, 0.05, 1)[0] and not judge_steer("arrived", ride, line, 0.01, 1)[0]
    ok, text = judge_steer("arrived", ride + [[4, 95, 0, 5, 3, False, 0.02, 5, "ground"]], line, 0.05, 1); assert not ok and "lowest -14.50 m against the line at 95,0 on ground" in text
    stand, walk = [[1, 2, 3], 0, 0, True, True, "ground", ""], [True, 9, 12, 1, [1, 2, 3], 12, False]
    assert [v[1] for v in walk_verdicts(stand, walk)] == [True, True] and not next(walk_verdicts([[1, 2, 3], -5, 0, True, True, "ground", ""], walk))[1]
    assert "never moved" in list(walk_verdicts(stand, [False, 60, 12, 12, [1, 2, 3], 0, False]))[1][2]
    ways = [["createUnit", 10, 0, "ground", 0, "", 99], ["setPos", 14, 4, "Land_House_F", 0, "", 99]]
    assert not judge_drop(ways, None)[0] and judge_drop(ways[:1], None)[0] and not judge_drop(ways[:1], 14)[0] and "Land_House_F" in judge_drop(ways, 14)[1]
    wide = [[0, 4, 4], [0.1, 0.5, 0.6]]
    assert judge_door([0, 5, 10], wide, [], 1, 0.15)[0] and not judge_door([0, 5, 10], wide, [], 1.2, 0.15)[0] and not judge_door([0, 30], wide, [], 1, 0.15)[0]
    assert "NO FLOOR from 0.1 m" in judge_door([0, "x"], wide, [], 1, 0.15)[1] and not judge_door([0, 0], wide, [[1, "Land_Wall_F"]], 1, 0.15)[0]
    assert groups(["--door", "1", "2", "--z", "5", "--door", "3"], "--door") == [["1", "2"], ["3"]]
    # a corridor 4 x 10 m on a 0.5 m grid: open ends, a wall along both sides with a 1 m doorway in the east one
    floor = [[0] * 8 for _ in range(20)]; walls = {(i, j) for i in (0, 7) for j in range(20)} - {(7, 9), (7, 10)}
    found = openings(floor, walls, 0, 0, 0.5, 0); assert [(d["direction"], d["width"]) for d in found] == [("north", 3.0), ("south", 3.0), ("east", 1.0)], found
    flat = lambda n, z=0.0: {(i, 0): [(z, 0, 0)] for i in range(n)}
    ramp = {(i, 0): [(0.4 * i, 0, 0)] for i in range(6)}; assert find_way(ramp, ((0, 0), 0), ((5, 0), 2))[0]
    kerb = flat(6); kerb[(3, 0)] = [(1.0, 0, 0)]; ok, way, _, why = find_way(kerb, ((0, 0), 0), ((5, 0), 0)); assert not ok and way == [(2, 0, 0)] and "step of 1.00 m up" in why
    low = flat(6); low[(3, 0)] = [(0.0, 0, 0), (1.2, 0, 0)]; ok, _, _, why = find_way(low, ((0, 0), 0), ((5, 0), 0)); assert not ok and why == "no head room"
    hole = flat(6); hole[(3, 0)] = []; assert "a gap" in find_way(hole, ((0, 0), 0), ((5, 0), 0))[3]
    fence = flat(6); fence[(2, 0)] = [(0.0, 1, 0)]; assert "a wall" in find_way(fence, ((0, 0), 0), ((5, 0), 0))[3]
    decks = {(i, j): [(0.0, 0, 0), (3.0, 0, 1)] for i in range(10) for j in range(2)}; decks.update({(i, 1): [(0.4 * i, 0, 2)] for i in range(1, 8)})
    ok, way, _, _ = find_way(decks, ((0, 0), 0), ((9, 0), 3)); assert ok and way[-1] == (9, 0, 1)
    row = ["site_1", [1, 2], [50, 50], 0, "RECTANGLE", 70, ["outpost"], True, "WEST", 20, 1, 1, [["site_2", 300, "EAST"]]]
    ok, text = marker_verdict(row, []); assert ok and "HELD BY ANOTHER SIDE" in text
    assert not marker_verdict(row, [["site_2", "site_1", 40, True, False, 0, 0, True]])[0] and not marker_verdict(row[:6] + [["outpost", "factory"]] + row[7:], [])[0]
    kinds = [["outposts", 40], ["towns", 61], ["controls", 80]]
    assert kinds_text(kinds, dict(outposts=39, towns=61, controls=86)) == ("181: 40 outposts (baseline +1), 61 towns, 80 controls (baseline -6)", [])
    assert kinds_text(kinds, dict(outposts=41))[1] == ["outposts"] and "FEWER" in kinds_text(kinds, dict(outposts=41))[0]
    town = ["Town", [100], False, 50, [[5, 3, 0, 1, [0, 0, 0], 48]], [], [["globalCivilianMax", 5]]]
    assert judge_town(town)[0] and not judge_town(town[:5] + [[["C_man_1", [1, 2, 0], "CIV"]]] + town[6:])[0] and not judge_town(town[:3] + [90] + town[4:])[0]
    assert "NOT A COMPARISON" in cap_note([[30.1, 29, 5, 0, 0]]) and "limit of 50" in cap_note([[49.5, 48, 5, 0, 1]]) and cap_note([[41, 30, 5, 0, 1]]) == ""
    legs = [dict(ok=i != 1, mode="SAFE", worst=w, **{"from": f, "to": t}) for i, (w, f, t) in enumerate(((5, "A", "B"), (90, "B", "C"), (3, "A", "C")))]
    assert summary("routes", legs) == "routes: 2 of 3 passed. SAFE: worst stretch off road 90 m (B to C). Failing: 1: B to C."
    assert "all touch B" in summary("routes", [dict(legs[0], ok=False), legs[1]])
    table = verdict_table([dict(legs[1], name="route B to C SAFE", text="x", length=900, off=100), dict(name="old | one", ok=True, text="t")], True).split("\n")
    assert table[2] == "| B | C | SAFE | 900 | 100 | 90 | FAIL |" and table[-1] == "| old \\| one | pass | t |", table
    assert read_places(["1", "2", "Town", "3", "4", "--snap", "5"]) == [[1, 2], "Town", [3, 4]]
    assert log_lines(["a 1", "a password=x", "b", "a 2", "a 3"], "^a", 2) == (["a 2", "a 3"], 1)
    ok, text, bad, taken = furniture_verdict(3, [[0, "standing", "a", 0.01], [1, "hung", "b", 1.2], [2, "off", "c", 0.3]], [["Land_x", [1, 2, 3], 4, [[2, "a"]]]])
    assert not ok and bad == [[2, "off", "c", 0.3]] and taken == [["Land_x", [1, 2, 3], 2, "a"]] and "1 not on a surface" in text and "1 taken" in text
    assert furniture_verdict(2, [[0, "standing", "a", 0], [1, "hung", "b", 1]], [])[0] and not furniture_verdict(3, [[0, "standing", "a", 0]], [])[0]
    print("selftest ok")


def opt(a, name, default=None, many=False):
    values = []
    for i, arg in enumerate(a):
        if arg != name: continue
        if values and not many: sys.exit(name + " may only be given once")
        if i+1 == len(a) or a[i+1].startswith("--"): sys.exit(name + " needs a value")
        for v in a[i+1:]:
            if v.startswith("--"): break
            values.append(v)
            if not many: break
    if many: return values
    return values[0] if values else default


OPTIONS = {
    "up": "--mod --no-mod --bridge --workshop --localmod --servermod --hc --idle --ready-when --ready-var --ready-timeout --preinit --preinit-all --clear-var --clear-prefix",
    "modcheck": "--workshop --localmod --hc --classes --profile", "run": "--label --hc --follow --out --no-stop --stop-on-error --json",
    "lint": "--compile", "log": "--hc --tail --since-start",
    "status": "--all --json", "report": "--all", "doctor": "--fix",
    "survey": "--grid --objects --roads --json", "scan": "--grid --out", "verdicts": "--name --failed --json --markdown",
    "ground": "--tol --sample --seed", "onground": "--within --ignore --mine", "look": "--at --fov --size --out", "furniture": "--tol --keep --built",
    "topdown": "--step --forbid --allow --cover --outline", "standin": "--minutes --side --move --list", "town": "--seconds --list",
    "steer": "--file --class --speed --one-way --floor-tol --max-damage", "walk": "--z1 --z2 --limit --one-way --behaviour --trace",
    "walkable": "--z1 --z2 --step --drop --grid --margin", "doors": "--door --z --min-width --max-step", "ladder": "--z", "drop": "--floor",
    "site": "--from --where --floor", "markers": "--point", "landing": "", "fps": "--minutes --at --load --against --min-ratio", "campaign": "", "soak": "",
    "drive": "--snap --class --limit --one-way --hc --facing-away --behaviour --passenger --max-off",
    "routes": "--snap --behaviour --max-off", "roads": "--max-height-error",
}


MANY = ("--class", "--localmod", "--servermod", "--workshop", "--ready-when", "--clear-var", "--clear-prefix", "--at", "--move", "--door", "--from", "--point")


def validate_options(args):
    if not args: return
    key = args[1] if args[0] == "scenario" and len(args) > 1 else args[0]
    known = OPTIONS.get(key, "").split() + (["--follow"] if args[0] == "scenario" else [])
    flags = {"--all", "--fix", "--no-mod", "--one-way", "--facing-away", "--passenger", "--follow", "--no-stop", "--stop-on-error", "--compile", "--since-start",
             "--objects", "--roads", "--failed", "--markdown", "--where", "--trace"}
    if key not in ("run", "survey"): flags.add("--json")
    if key == "drive": flags.add("--hc")
    for arg in args[1:]:
        if not arg.startswith("--"): continue
        if arg not in known: sys.exit("unknown option " + arg)
        if arg in flags:
            if args.count(arg) > 1: sys.exit(arg + " may only be given once")
        else:
            opt(args, arg, many=arg in MANY or (key == "routes" and arg == "--behaviour"))
    for x, y in ("--mod", "--no-mod"), ("--preinit", "--preinit-all"), ("--no-stop", "--stop-on-error"):
        if x in args and y in args: sys.exit("choose %s or %s" % (x, y))
    if key == "status" and "--json" in args and "--all" not in args: sys.exit("--json needs --all")


if __name__ == "__main__":
    a = sys.argv[1:]; words = None
    if a[:1] == ["run"] and "--" in a: words = a[a.index("--") + 1:]; a = a[:a.index("--")]
    if a[:1] != ["gm"]: validate_options(a)
    cmd = a[0] if a else ""
    if cmd == "scenario" and "--follow" in a:
        a.remove("--follow"); ON_ROW = lambda tag, text: print("%s|%s" % (tag, text), flush=True)
    if cmd == "up" and len(a) > 1:
        many = lambda name: opt(a, name, many=True)
        up(a[1], "none" if "--no-mod" in a else opt(a, "--mod"), opt(a, "--bridge"), many("--workshop"), int(opt(a, "--hc", 0)), int(opt(a, "--idle", 20)),
           many("--localmod"), many("--servermod"), many("--ready-when"), opt(a, "--ready-var"), int(opt(a, "--ready-timeout", 300)),
           opt(a, "--preinit"), opt(a, "--preinit-all"), many("--clear-var"), many("--clear-prefix"))
    elif cmd == "run" and len(a) > 1: cli_run(a[1:], words)
    elif cmd == "lint" and len(a) > 1: sys.exit(0 if lint([x for x in a[1:] if x != "--compile"], "--compile" in a) else 1)
    elif cmd == "log" and len(a) > 1: sys.exit(0 if show_log(a[1:]) else 1)
    elif cmd == "gm" and len(a) > 1:
        if not running() or not os.path.isdir(SPOOL): sys.exit("the bridge runs on the live profile: test/bed.py up live")
        open(ROOT + "/last", "w").close(); sys.exit(a3gm.main(["--container", NAME, *a[1:]]))
    elif cmd == "scenario" and len(a) > 1 and a[1] in SCENARIOS: sys.exit(0 if SCENARIOS[a[1]](a[2:]) else 1)
    elif cmd == "scenario": print("\n".join("  " + ("roads: not set up" if f == s_roads and not C["roads"] else f.__doc__) for f in SCENARIOS.values()))
    elif cmd == "modcheck" and "--classes" in a: sys.exit(0 if check_classes(opt(a, "--classes"), opt(a, "--profile", "live")) else 1)
    elif cmd == "modcheck": sys.exit(0 if modcheck(opt(a, "--workshop", many=True), opt(a, "--localmod", many=True), int(opt(a, "--hc", 0))) else 1)
    elif cmd == "survey" and len(a) > 4: survey(a[1:])
    elif cmd == "scan" and len(a) > 1: sys.exit(0 if scan(a[1:]) else 1)
    elif cmd == "verdicts": verdicts(a[1:])
    elif cmd == "fetch" and len(a) > 1: fetch(a[1:])
    elif cmd == "status" and "--all" in a: status_all(os.path.dirname(ROOT), "--json" in a)
    elif cmd == "report" and "--all" in a: report_all(os.path.dirname(ROOT))
    elif cmd == "status": status()
    elif cmd == "errors": errors()
    elif cmd == "report": report(a[1] if len(a) > 1 else None)
    elif cmd == "down": down()
    elif cmd == "doctor": doctor("--fix" in a)
    elif cmd == "_recover": recover()
    elif cmd == "_watch": watch()
    elif cmd == "selftest": selftest()
    else: sys.exit(__doc__)
