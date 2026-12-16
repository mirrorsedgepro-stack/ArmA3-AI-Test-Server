#!/usr/bin/env python3
"""The private test bed: one command for every test setup of the Arma server. Never the live one.

  bed.py up <profile> [--mod DIR | --no-mod] [--bridge PBO] [--workshop ID ...] [--localmod DIR ...] [--hc N] [--idle MIN]
  bed.py run <file.sqf | -> [timeout s] [--label NAME]      run a script, print what it reports ([tag, data] call CHRT_out)
  bed.py scenario <name> [args]          a packaged test from test/scenarios (bed.py scenario lists them)
  bed.py modcheck [--workshop ID ...] [--localmod DIR ...] [--hc N]    is a mod safe to add? (starts and stops its own servers)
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

DEFAULTS = dict(
    live="", volume="/var/lib/pterodactyl/volumes/{live}", work="~/chr-work", prefix="chrtest",
    image="pterodactyl-arma3-antistasi-arm64:1", cores="0-4,10-14", uid=988, gid=988, group="docker",
    entrypoint="FEX", env=["FEX_ROOTFS=/opt/x86-rootfs"], memory="24g", hc_memory="12g",
    port=2402, live_port=2412, workshop="steamapps/workshop/content/107410",
    base_mods=["583496184", "1128256978"], mod_folder="@chr_continued", mission="chrtest.chernarusredux",
    inspect_mission="chr_inspect.chernarusredux", bridge="servermods/@a3gm", framework="servermods/@a3kf",
    live_config="configs/main.cfg", basic="configs/basic.cfg", profiles_path="configs/profiles",
    live_name="antistasi_server", build=[], roads=[],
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
ROOT = os.path.join(os.path.realpath(os.path.expanduser(C["work"])), "test" + _S); M = ROOT + "/merged"; Q = M + "/chrtest/q"; STATE = ROOT + "/bed.json"
NAME = C["prefix"] + _S; IMAGE = C["image"]
if os.path.commonpath([os.path.realpath(VOL), os.path.realpath(ROOT)]) in (os.path.realpath(VOL), os.path.realpath(ROOT)):
    sys.exit("test and live folders must be separate")
CORES = C["cores"]
W = C["workshop"]
SIZE, FILES, TICK = 262144, 20000, 2             # command queue, must match test/mission/init.sqf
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
        for key, value in info.items(): print("slot", number, key, value)
        if fix and items.get(name) not in ("running", "paused", "restarting") and any(info.values()):
            subprocess.run([sys.executable, os.path.abspath(__file__), "_recover"],
                           env=dict(os.environ, CHR_BED_SLOT=str(number)), check=True)


def recover():
    if containers().get(NAME) in ("running", "paused", "restarting"): return
    down("recovery")


def mount():
    for d in ("upper", "work", "merged", "runs"): os.makedirs(ROOT + "/" + d, exist_ok=True)      # a new slot starts empty
    if M not in mounted() and not os.path.ismount(M):
        step("mount", lambda: sudo("mount", "-t", "overlay", "overlay", "-o", "lowerdir=%s,upperdir=%s/upper,workdir=%s/work" % (VOL, ROOT, ROOT), M))
        sudo("chown", OWNER, M)


def lifecycle(fn):
    def wrapped(*args, **kwargs):
        if LIVE == NAME or re.fullmatch(re.escape(NAME) + r"-hc[0-9]+", LIVE):
            sys.exit("test name overlaps live server")
        return locked(ROOT + "/.lifecycle", lambda: fn(*args, **kwargs))
    return wrapped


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
def start(profile, mod=None, bridge=None, workshop=(), hc=0, idle=20, localmod=()):
    times = {}; mark = timer(times)
    p = PROFILES.get(profile) or sys.exit("profile: one of " + ", ".join(PROFILES))
    if running(): sys.exit("a test server is already up (bed.py status); one at a time: bed.py down first")
    if profile == "inspect" and SLOT != "1": sys.exit("inspect binds host ports: slot 1 only")
    if hc and profile == "map": sys.exit("the plain test mission has no headless client slot: use antistasi, live or inspect")
    live = profile == "live"; no_mod = mod == "none"
    override = bool(mod or bridge)
    if live:
        top = [l for l in sh("docker", "top", LIVE, "-o", "pid,args").stdout.split("\n") if "arma3server_x64" in l and "-client" not in l]
        found = re.search(r'-mod="([^"]*)"', top[0]) if top else None
        mods = (found or sys.exit("the live server is not running: its mod list is read from its process"))[1]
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
    mount()
    mark("mount")

    for role in ("map", "antistasi"):
        dest = M + "/" + PROFILES[role]["cfg"]
        if not os.path.exists(dest):
            with open(HERE + "/cfg/" + role + ".cfg") as f: template = f.read()
            data = template.replace("@JOIN@", secrets.token_urlsafe()).replace("@ADMIN@", secrets.token_urlsafe())
            sudo("install", "-o", UID, "-g", GROUP, "-m", "640", "/dev/stdin", dest,
                 input=data.replace("@MISSION@", C["mission"]))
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
    extra = ""
    for i in workshop:                         # only what is on disk: bed.py fetch downloads into the test copy
        if not os.path.isdir("%s/%s/%s" % (M, W, i)): sys.exit("Workshop item %s is not on disk: test/bed.py fetch %s" % (i, i))
        if not live or "/%s;" % i not in mods + ";": extra += ";%s/%s" % (W, i)
    for n, d in enumerate(localmod):           # a mod folder of ours (has addons/), copied into the test copy
        sudo("rm", "-rf", "%s/@chrt_x%d" % (M, n)); sudo("cp", "-r", d, "%s/@chrt_x%d" % (M, n))
        sudo("chown", "-R", OWNER, "%s/@chrt_x%d" % (M, n)); extra += ";@chrt_x%d" % n
    if live:
        port = C["live_port"]; mods += extra
        cmd = base + ["--name", NAME, "--memory", C["memory"], "--network", "none", IMAGE, "./arma3server_x64", "-limitFPS=50",
                      "-world=empty", "-cfg=/home/container/" + C["basic"], "-autoInit", "-mod=" + mods, "-config=" + p["cfg"],
                      "-port=%d" % port, "-name=" + C["live_name"], "-profiles=/home/container/" + C["profiles_path"], "-filePatching",
                      "-serverMod=" + C["framework"] + ";" + C["bridge"] + (";@chrt_q" if p["queue_mod"] else "")]
    else:
        port = C["port"]
        mods = (";".join("%s/%s" % (W, i) for i in C["base_mods"] + p["ids"]) + extra + ("" if no_mod else ";" + C["mod_folder"])).lstrip(";")
        # host ports only for slot 1 (inspect joins through them); a second bed would collide on them
        ports = [x for ip in binds for x in ("-p", f"{ip}:{port}-{port+3}:{port}-{port+3}/udp")] if SLOT == "1" else []
        cmd = base + ["--name", NAME, "--memory", C["memory"]] + ports + [IMAGE, "./arma3server_x64", "-port=%d" % port, "-config=" + p["cfg"],
                      "-cfg=" + C["basic"], "-profiles=testprofiles", "-name=chrtest", "-filePatching", "-autoInit", "-limitFPS=50",
                      "-world=empty", "-mod=" + mods + (";@chrt_q" if p["queue_mod"] else "")]
    t0 = time.time()
    r = sh(*cmd)
    if r.returncode: sys.exit("docker run: " + r.stderr.strip()[-400:])
    mark("run")
    run_dir = "%s/runs/%s-%s" % (ROOT, time.strftime("%Y%m%d-%H%M%S"), profile); os.makedirs(run_dir)
    st = dict(profile=profile, override=override, started=t0, idle=idle, hc=hc, run=run_dir, port=port, binds=binds, added=extra,
              mods=mods.replace(extra, "") if extra else mods)
    json.dump(st, open(STATE, "w"))
    while not any("CHRT|boot|" in l for l in logs()):
        if not running(): sys.exit("the test server stopped while starting:\n" + "\n".join(logs("--tail", "15")))
        if time.time() - t0 > 900: sys.exit("no boot line after 15 minutes (bed.py down to stop it)")
        time.sleep(5)
    st["boot_s"] = round(time.time() - t0); json.dump(st, open(STATE, "w"))
    mark("boot")
    for i in range(hc):                        # real headless clients, like the live server's
        r = sh(*base, "--name", "%s-hc%d" % (NAME, i + 1), "--memory", C["hc_memory"], "--network", "container:" + NAME, IMAGE,
               "./arma3server_x64", "-client", "-connect=127.0.0.1", "-port=%d" % port, "-password=" + password,
               "-profiles=hcprofiles%d" % (i + 1), "-name=chrhc%d" % (i + 1), "-limitFPS=50", "-world=empty", "-mod=" + mods)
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
        if re.search(C["log_lines"], l): print("  " + l.strip())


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


def record_command(st, label, script, tok, t0, lines, started, outcome, result=None):
    rows = join_parts(lines, tok)
    fps = [float(v) for t, v in rows if t == "__fps" and "<part lost>" not in v]
    rows = [r for r in rows if r[0] != "__fps"]
    errors = parse_errors(lines); new = split_new(errors, st["profile"])
    rec = dict(t=time.strftime("%H:%M:%S"), label=label, seconds=round(time.time() - t0), fps=fps,
               rows=len(rows), errors=errors, new=new, result=result, script=script, started=started, outcome=outcome)
    with open(st["run"] + "/commands.jsonl", "a") as f: f.write(json.dumps(rec) + "\n")
    with open(st["run"] + "/out.jsonl", "a") as f: f.write(json.dumps(dict(label=label, rows=rows)) + "\n")
    # Packaged scenarios produce their verdicts in Python and must not emit this tag too.
    for tag, raw in rows:
        if tag == "verdict": verdict(*parse_verdict(raw))
    return rows, result, new


def run(code, timeout=600, label="script"):
    """Run SQF on the test server -> (rows [(tag, text)], result text or None, new script errors during the run)."""
    import fcntl
    st = state()
    if not st or not running(): sys.exit("the test bed is not up: test/bed.py up <profile>")
    tok = "%d-%d" % (os.getpid(), time.time() * 1000 % 10**9); rid = "//ID " + tok
    body = (rid + "\n" + PRE.replace("TOK", tok) + strip_comments(code).replace("call CHRT_out", "call _chrtOut") + POST).encode()
    script = save_script(st["run"], code, label)
    if len(body) > SIZE:
        record_command(st, label, script, tok, time.time(), [], False, "too long")
        sys.exit("script too long for one command file; split it")
    boot = [l for l in logs("-t") if "CHRT|boot|" in l] or sys.exit("the test server has not booted (no CHRT|boot line)")
    boot_t = datetime.datetime.fromisoformat(boot[-1].split()[0][:26].rstrip("Z")).replace(tzinfo=datetime.timezone.utc).timestamp()
    busy = marker("busy")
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
            if b is not None: break
            stopped = not running()
            if time.time() - t0 > timeout or stopped:
                record_command(st, label, script, tok, t0, lines[a:] if a is not None else [],
                               a is not None, "server stopped" if stopped else "timeout")
                if stopped: sys.exit("the test server stopped during the run")
                print("The script may still be running on the server. Use down then up to clear it.", file=sys.stderr)
                sys.exit("timeout: no CHRT|done line after %d s (%s)" % (timeout, label))
    finally:
        os.unlink(busy); open(ROOT + "/last", "w").close()
    done = lines[b][lines[b].index("CHRT|done|") + 10:]
    result = None if done.endswith(',"nil"]') else done
    return record_command(st, label, script, tok, t0, lines[a:b + 1], a is not None,
                          "no result" if result is None else "ok", result)


def cli_run(argv):
    src = argv[0]
    timeout = int(argv[1]) if len(argv) > 1 and argv[1] != "--label" else 600
    label = opt(argv, "--label", "stdin" if src == "-" else os.path.basename(src))
    if src == "-": code = sys.stdin.read()
    else:
        with open(src, encoding="utf8", newline="") as f: code = f.read()
    rows, result, new = run(code, timeout, label)
    for tag, text in rows: print("%s|%s" % (tag, text))
    for e in new: print("ERROR:", e, file=sys.stderr)
    if result is None:                         # a script that does not compile ends like this, silently
        print("the script returned nothing: it did not compile, or it ended without a value", file=sys.stderr); sys.exit(2)
    print("done|" + result)
    if any(tag == "verdict" and not parse_verdict(raw)[1] for tag, raw in rows): sys.exit(3)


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
    with open(st["run"] + "/verdicts.jsonl", "a") as f: f.write(json.dumps(dict(t=time.strftime("%H:%M:%S"), name=name, ok=ok, text=text, **more)) + "\n")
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
    with open(st["run"] + "/verdicts.jsonl", "a") as f: f.write(json.dumps(dict(t=time.strftime("%H:%M:%S"), name="drive picture", ok=True, text="", picture=pic)) + "\n")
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
    return not bad, "towns %d (save %d), new to the save: %s, missing or different support: %s" % (
        len(names), len(gov), ", ".join(added) or "none", ", ".join(bad) or "none")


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
    ok = towns_ok and hcs >= st["hc"] and not new
    verdict("campaign", ok, "loaded in %s s; %s; sites %d, new to the save: %s; "
            "rebel money %s (save %s); headless clients %d of %d; %d units, %d vehicles, %s; script errors: %d different, %d new"
            % (st.get("load_s", "?"), description, markers, unknown or "none", money, saved_money,
               hcs, st["hc"], units, veh, frame_text(st, base), len(count), len(new)))
    if ok and not baseline_allowed(st):
        print("baseline unchanged: test overrides, added mods or missing clean load record")
    if ok and baseline_allowed(st):   # what later mod checks are compared with
        json.dump(dict(clean=True, mods=st["mods"], boot_s=st["boot_s"], load_s=st["load_s"], **frames,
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


def s_roads(a=()):
    """roads: (map profile) this mod's roads: ground, loose ends, trees, things standing in the roadway (north.py check)"""
    if not C["roads"]: sys.exit("roads is not set up: configure roads in bed.toml")
    out = sh(*C["roads"], check=True).stdout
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
        with open(st["run"] + "/verdicts.jsonl", "a") as f: f.write(json.dumps(dict(t=time.strftime("%H:%M:%S"), name="routes picture " + mode, ok=True, text="", picture=pic)) + "\n")
    return good


SCENARIOS = dict(drive=s_drive, site=s_site, campaign=s_campaign, soak=s_soak, roads=s_roads, routes=s_routes)


@lifecycle
def fetch(ids):
    """Download Workshop items into the test copy only, with the server's own SteamCMD and its saved login."""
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
                        "import workshop; workshop.download(%r); [workshop.lowercase_dir(workshop.ARMA_DIR + '/' + workshop.WORKSHOP + m) for m in %r]" % (list(ids), list(ids))],
                       env=dict(os.environ, STEAM_USER=user))
    sys.exit(r.returncode)


def modcheck(workshop, localmod, hc=0):
    """A mod before it goes live: the live copy without it (kept as the baseline) and with it, compared."""
    if running(): sys.exit("bed.py down first: the mod check starts its own test servers")
    live = sh("docker", "top", LIVE, "-o", "pid,args").stdout
    # up("live") clears the previous mod and bridge overrides before either measurement.
    base_f = ROOT + "/baseline-live.json"; base = json.load(open(base_f)) if os.path.exists(base_f) else {}
    if not base.get("towns") or not base.get("clean") or '-mod="%s"' % base["mods"] not in live and "-mod=%s " % base["mods"] not in live:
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
            h.append("<h2>Picture, %s</h2><img alt='paths the test vehicles took' src='data:image/png;base64,%s'>" % (v["t"], base64.b64encode(open(v["picture"], "rb").read()).decode()))
    errs = sm.get("errors", {})
    h.append("<h2>Script errors</h2><p>%d different since the start, <b class=%s>%d new</b> (not on the known list of this profile).</p><table><tr><th>Count<th><th>Error</tr>" % (
        len(errs), "no" if sm.get("new") else "ok", len(sm.get("new", []))))
    for x, n in sorted(errs.items(), key=lambda i: (i[0] not in sm.get("new", []), -i[1])):
        h.append("<tr><td>%d<td class=%s>%s<td><code>%s</code></tr>" % (n, "no" if x in sm["new"] else "", "new" if x in sm["new"] else "known", e(x)))
    h.append("</table><h2>Commands</h2><table><tr><th>Time<th>Script<th>Outcome<th>Seconds<th>Frames/s before, after<th>Rows<th>New errors</tr>")
    for c in cmds:
        link = e(c["label"])
        if c.get("script"): link = '<a href="%s">%s</a>' % (e(c["script"]), link)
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
    "up": "--mod --no-mod --bridge --workshop --localmod --hc --idle",
    "modcheck": "--workshop --localmod --hc", "run": "--label",
    "status": "--all --json", "report": "--all", "doctor": "--fix",
    "drive": "--class --limit --one-way --hc --facing-away --behaviour --passenger --max-off",
    "routes": "--behaviour --max-off",
}


def validate_options(args):
    if not args: return
    key = args[1] if args[0] == "scenario" and len(args) > 1 else args[0]
    known = OPTIONS.get(key, "").split()
    flags = {"--all", "--json", "--fix", "--no-mod", "--one-way", "--facing-away", "--passenger"}
    if key == "drive": flags.add("--hc")
    for arg in args[1:]:
        if not arg.startswith("--"): continue
        if arg not in known: sys.exit("unknown option " + arg)
        if arg in flags:
            if args.count(arg) > 1: sys.exit(arg + " may only be given once")
        else:
            opt(args, arg, many=arg in ("--class", "--localmod", "--workshop") or (key == "routes" and arg == "--behaviour"))
    if "--mod" in args and "--no-mod" in args: sys.exit("choose --mod or --no-mod")
    if key == "status" and "--json" in args and "--all" not in args: sys.exit("--json needs --all")


if __name__ == "__main__":
    a = sys.argv[1:]; validate_options(a); cmd = a[0] if a else ""
    if cmd == "up" and len(a) > 1:
        up(a[1], "none" if "--no-mod" in a else opt(a, "--mod"), opt(a, "--bridge"), opt(a, "--workshop", many=True), int(opt(a, "--hc", 0)), int(opt(a, "--idle", 20)), opt(a, "--localmod", many=True))
    elif cmd == "run" and len(a) > 1: cli_run(a[1:])
    elif cmd == "scenario" and len(a) > 1 and a[1] in SCENARIOS: sys.exit(0 if SCENARIOS[a[1]](a[2:]) else 1)
    elif cmd == "scenario": print("\n".join("  " + ("roads: not set up" if f == s_roads and not C["roads"] else f.__doc__) for f in SCENARIOS.values()))
    elif cmd == "modcheck": sys.exit(0 if modcheck(opt(a, "--workshop", many=True), opt(a, "--localmod", many=True), int(opt(a, "--hc", 0))) else 1)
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
