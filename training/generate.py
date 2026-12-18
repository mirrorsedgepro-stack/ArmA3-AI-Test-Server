#!/usr/bin/env python3
"""Build the A3GM training set: requests a Game Master might type, paired with the right answer.

  python3 training/generate.py              -> training/data/train.jsonl, training/data/held.jsonl
  python3 training/generate.py --selftest   checks every file edit still applies to bridge/functions

Each row is {"messages": [system, user, assistant], "kind": ..., "template": ...} (the chat format Unsloth's
trainer takes). The answer format is in training/README.md. Settings and their ranges are read from the SQF,
so the rows follow the code. File edits come from training/edits.py and are turned into diffs against the
current files, so they always apply. Rows from some templates are held back (held.jsonl) to score a model on
wordings it never saw.
"""

import difflib
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FN = ROOT / "bridge" / "functions"
OUT = ROOT / "training" / "data"
sys.path.insert(0, str(ROOT / "training"))
from edits import EDITS  # noqa: E402

SYSTEM = (ROOT / "training" / "system.txt").read_text().strip()


def num(expr):
    """'1 / 20' -> 0.05; plain SQF number arithmetic only."""
    if not re.fullmatch(r"[0-9.\s/*+-]+", expr):
        raise ValueError(expr)
    return eval(expr)  # noqa: S307 (digits and operators only, checked above)


def fmt(v):
    v = round(v, 4)
    return str(int(v)) if v == int(v) else repr(v)


def tunables():
    """name -> (default, min, max, text), from the SQF."""
    src = {p.name: p.read_text() for p in FN.glob("*.sqf")}
    out = {}
    ns = src["fn_nightscale.sqf"]
    block = ns[ns.index("A3GM_ns_curves = ["):ns.index("];", ns.index("A3GM_ns_curves = ["))]
    for key, v0, v1, lo, hi, text in re.findall(r'\["(\w+)",\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*"([^"]+)"\]', block):
        out[f"ns.{key}.start"] = (num(v0), num(lo), num(hi), text + ", on night 1")
        out[f"ns.{key}.full"] = (num(v1), num(lo), num(hi), text + ", from night ns.full")
    for text in src.values():
        for name, var, lo, hi, desc in re.findall(r'\["([\w.]+)", "(A3GM_\w+)", ([\d.]+), ([\d.]+), "([^"]+)"\] call A3GM_fnc_tunable', text):
            m = None
            for t in src.values():
                m = m or re.search(rf"^{var} = ([^;]+);", t, re.M)
            out[name] = (num(m.group(1)), num(lo), num(hi), desc)
    return out


def answer(cmds=(), note="", diff=None, steps=None):
    parts = [f"a3gm {c}" for c in cmds]
    if diff:
        parts.append("```diff\n" + diff.rstrip("\n") + "\n```")
    if steps:
        parts += steps
    if note:
        parts.append("note: " + note)
    return "\n".join(parts)


def row(kind, template, user, ans):
    return {"kind": kind, "template": template,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user},
                         {"role": "assistant", "content": ans}]}


# --- command rows -----------------------------------------------------------------------------------------

PLAYERS = ["Alex", "Sam", "Jordan", "Riley", "Casey", "Morgan", "Kai", "Robin", "Quinn", "Drew"]
GRIDS = ["045123", "071098", "112034", "033145", "098076", "128112", "061059", "014167"]

# per setting: plain-language wordings (value goes into {v}); held-out ones are marked with a leading "!"
WORDS = {
    "ns.full": ["make the nights reach full difficulty by night {v}", "nights should max out after {v} nights",
                "!the scaling should top out on night {v}"],
    "ns.on": ["turn night scaling {onoff}", "switch the night difficulty scaling {onoff}", "!night scaling {onoff} please"],
    "ns.pertown.start": ["start outbreaks at {v} zombies a town", "early nights: {v} zombies per infested town",
                         "!first night towns should have {v} zeds"],
    "ns.pertown.full": ["late in the campaign towns should get {v} zombies", "max zombies per town at full difficulty: {v}",
                        "!at the end each infested town gets {v} zombies"],
    "ns.cap.full": ["allow up to {v} outbreak zombies in total late on", "the total zombie cap at full should be {v}"],
    "ns.cap.start": ["total zombie cap on early nights {v}"],
    "ns.heli.start": ["chance of a night helicopter on early nights {v}", "early helicopter chance {v}"],
    "ns.heli.full": ["helicopter drops at full difficulty: chance {v} a night", "!late campaign heli chance {v}"],
    "ns.helizombie.full": ["share of zombie helicopters late on {v}", "late nights: {v} of helicopters should carry zombies"],
    "ns.helizeds.full": ["put {v} zombies in the zombie helicopter late on", "zombie heli carries {v} at full difficulty"],
    "ns.helizeds.start": ["zombie helicopter brings {v} zombies on early nights"],
    "ns.crates.start": ["{v} supply crates a night at the start", "night caches on night 1: {v}"],
    "ns.crates.full": ["late on drop {v} crates a night", "!crates per night at full difficulty: {v}"],
    "ns.overcast.full": ["late nights should have at least {v} overcast", "darker late nights: overcast floor {v}"],
    "ns.fog.full": ["late nights fog at least {v}", "!fog floor at full difficulty {v}"],
    "ns.missionmoney.full": ["pay {v} for missions done at night late on", "night mission bonus at full: {v}"],
    "ns.missionmoney.start": ["night mission bonus on early nights {v}", "pay {v} for a mission finished at night early on"],
    "ns.missionsupport.full": ["night missions late on give {v} support"],
    "ns.survivemoney.start": ["give each player {v} for surviving the first nights", "survival bonus per player early {v}"],
    "ns.survivemoney.full": ["!survival bonus per player late {v}", "late on each survivor gets {v}"],
    "ns.survivefaction.full": ["faction gets {v} when the team survives a late night"],
    "ns.outbreak.start": ["outbreak chance early on {v}", "!chance of an outbreak on night 1 {v}"],
    "ns.outbreak.full": ["outbreak chance at full difficulty {v}", "late nights outbreak chance {v}"],
    "boss.chance": ["make SCP-096 come on {pct} of nights", "boss chance {v}", "!the 096 should show up {pct} of nights"],
    "boss.health": ["give SCP-096 {v} health", "!096 health {v}"],
    "boss.speed": ["SCP-096 should run at {v} m/s", "make the boss run {v} metres a second"],
    "horror.chance": ["horror props in {pct} of towns at night", "!horror mod dressing chance {v}"],
}
GENERIC = ["set {name} to {v}", "{name} = {v}", "change {name} to {v} please"]


def pick_value(lo, hi, default, rng, integer):
    for _ in range(20):
        v = rng.uniform(lo, hi)
        v = round(v) if integer else round(v, 2)
        if v != default:
            return v
    return hi


def setting_rows(tun, rng):
    rows = []
    for name, (default, lo, hi, text) in sorted(tun.items()):
        integer = all(float(x).is_integer() for x in (default, lo, hi)) and hi > 1
        words = WORDS.get(name, []) + [rng.choice(GENERIC)]
        for w in words:
            held = w.startswith("!")
            w = w.lstrip("!")
            for _ in range(2 if name in WORDS else 1):
                if name == "ns.on":
                    on = rng.random() < 0.5
                    user = w.format(onoff="on" if on else "off", name=name, v=int(on), pct="")
                    rows.append(row("set", ("held:" if held else "") + w, user, answer([f"SET ns.on {int(on)}"], "kept across restarts")))
                    continue
                v = pick_value(lo, hi, default, rng, integer)
                user = w.format(name=name, v=fmt(v), pct=f"{round(v * 100)}%")
                rows.append(row("set", ("held:" if held else "") + w, user,
                                answer([f"SET {name} {fmt(v)}"], f"{text}; was {fmt(default)}, kept across restarts")))
        # out of range: say so, send nothing
        bad = hi * 2 + (10 if hi >= 10 else 1)
        user = rng.choice(GENERIC).format(name=name, v=fmt(bad), pct="")
        rows.append(row("range", "range", user, answer([], f"{name} takes {fmt(lo)} to {fmt(hi)}; {fmt(bad)} would be refused. "
                                                         f"Nothing sent: tell me a value in that range.")))
        # back to default
        rows.append(row("reset", "reset", rng.choice([f"put {name} back to default", f"reset {name}", f"undo my change to {name}"]),
                        answer([f"RESET {name}"], f"back to {fmt(default)}")))
    rows.append(row("reset", "reset-all", "reset every setting to the defaults", answer(["RESET all"], "every setting back to the code's value")))
    # relative changes from the defaults in the system prompt
    rel = [
        ("make zombie waves bigger later in the campaign", ["SET ns.pertown.full 45", "SET ns.cap.full 110"],
         "late towns 35 -> 45 zombies, total cap 90 -> 110; TUNE ns.pertown first if it was already changed"),
        ("nights get hard too fast", ["SET ns.full 45"], "full difficulty on night 45 instead of 30: the same curve, stretched"),
        ("nights should get hard quicker", ["SET ns.full 20"], "full difficulty on night 20 instead of 30"),
        ("more helicopter drops", ["SET ns.heli.start 0.5", "SET ns.heli.full 0.9"], "night helicopter chance 0.33->0.5 early, 0.75->0.9 late"),
        ("fewer zombie helicopters, more friendly ones", ["SET ns.helizombie.start 0.15", "SET ns.helizombie.full 0.3"],
         "zombie share 0.25->0.15 early, 0.5->0.3 late"),
        ("nights aren't dark enough late on", ["SET ns.overcast.full 0.85", "SET ns.fog.full 0.35"], "late floors: overcast 0.7->0.85, fog 0.25->0.35"),
        ("too much fog at night, players can't see anything", ["SET ns.fog.full 0.12"], "late fog floor 0.25 -> 0.12"),
        ("double the night bonuses", ["SET ns.missionmoney.start 4000", "SET ns.missionmoney.full 12000", "SET ns.survivemoney.start 2000",
                                      "SET ns.survivemoney.full 6000", "SET ns.survivefaction.start 4000", "SET ns.survivefaction.full 12000"],
         "mission and survival money doubled at both ends"),
        ("more loot crates at night", ["SET ns.crates.start 2", "SET ns.crates.full 4"], "crates a night 1->2 early, 3->4 late"),
        ("turn the night difficulty off but keep everything else", ["SET ns.on 0"], "every scaled value stays at its night-1 value; no crates or bonuses"),
        ("what are the night scaling numbers right now", ["TUNE ns."], "every ns. setting with its range"),
        ("show me all the settings", ["TUNE"], ""),
        ("what can I change about SCP-096", ["TUNE boss."], ""),
    ]
    for user, cmds, note in rel:
        rows.append(row("relative", "relative", user, answer(cmds, note)))
    return rows


def command_rows(rng):
    rows = []
    def add(t, user, cmds, note="", held=False):
        rows.append(row("command", ("held:" if held else "") + t, user, answer(cmds, note)))
    for _ in range(6):
        p, g = rng.choice(PLAYERS), rng.choice(GRIDS)
        h = rng.choice([20, 21, 22, 23, 0, 1, 2])
        add("night", rng.choice(["make it night", "skip to night", "jump to night time", "set the time to night"]), [f"SETTIME {h}"], "the game clock; night counting and the night events follow on their own")
        add("day", rng.choice(["make it day", "skip to the morning", "set it to midday"]), [f"SETTIME {rng.choice([7, 9, 12])}"])
        add("settime", f"set the time to {h:02d}:30", [f"SETTIME {h} 30"])
        s = rng.choice([1, 2, 4, 6, 8, 12])
        add("speed", rng.choice([f"time speed x{s}", f"make time run {s} times faster", f"set the timespeed to {s}"]), [f"TIMESPEED {s}"],
            "x4 is the live pace: about 4 h of day and 2 h of night")
        add("speed-bad", "time speed 500", [], "TIMESPEED takes 0.1 to 120 (the engine's range); nothing sent")
        add("zheli-z", rng.choice([f"send a zombie helicopter", "call in the zombie heli now", "zombie helicopter drop now"]), ["ZHELI zombie"],
            "lands near a random player and unloads its zombies at the door", held=_ == 5)
        add("zheli-g", rng.choice(["send the friendly night helicopter", "good helicopter now"]), ["ZHELI good"])
        add("zheli-off", rng.choice(["no more night helicopters", "turn the night helicopter off"]), ["ZHELI 0"])
        add("boss", rng.choice(["send SCP-096 now", "release the 096", "boss event now"]), ["BOSS now"], "needs the SCP-096 mod and a player on")
        add("boss-off", "turn the SCP-096 nights off", ["BOSS 0"])
        add("outbreak", rng.choice(["start a zombie outbreak", "outbreak now", "fill the towns with zombies"]), ["OUTBREAK"],
            "at the next night check (15 s); only at night", held=_ == 5)
        add("outbreak-day", "start a zombie outbreak right now even though it's day", ["SETTIME 22", "OUTBREAK"],
            "outbreaks only happen at night, so the clock goes to 22:00 first")
        add("crate", rng.choice([f"drop a supply crate near {p}", f"give {p} a night cache", f"crate for {p}"]), [f"CRATE {p}"])
        add("crate-any", "drop a supply crate somewhere", ["CRATE"])
        add("state", rng.choice(["what's the server doing", "server status", "how many zombies are out", "is it night on the server",
                                 "what night are we on", "fps check"]), ["STATE"], "date, night, night number and level, weather, players, fps, zombies, crates, money")
        add("nightno", rng.choice(["what night is the campaign on", "which night number are we at"]), ["NIGHTNO"])
        n = rng.choice([1, 5, 10, 20, 30])
        add("nightno-set", rng.choice([f"set the campaign to night {n}", f"pretend we're on night {n}"]), [f"NIGHTNO {n}"],
            "the night counter; difficulty follows it straight away")
        w = rng.choice([("make it rain", "WEATHER 0.8 0.6 0.05"), ("heavy storm now", "WEATHER 1 1 0.1"),
                        ("clear skies please", "WEATHER 0 0 0"), ("foggy morning", "WEATHER 0.4 0 0.3")])
        add("weather", w[0], [w[1]], "holds the weather cycle for 30 minutes, then it carries on")
        add("weathercycle", rng.choice(["stop the automatic weather", "freeze the weather"]), ["WEATHERCYCLE 0"])
        add("say", rng.choice([f"tell everyone the HQ is under attack", "announce a supply drop", "radio: stay together tonight"]),
            [rng.choice(['SAY "All stations, Overlord. The HQ is under attack."', 'SAY "All stations, Overlord. Supply drop inbound."',
                         'SAY "All stations, Overlord. Stay together tonight."'])])
        add("scare", f"scare {p}", [f"SCARE {p}"], "only works at night", held=_ == 5)
        add("airdrop", rng.choice([f"ammo drop for {p}", f"send {p} an ammo crate"]), [f"AIRDROP AMMO {p}"])
        add("airdrop-med", f"medical supplies to {p}", [f"AIRDROP MEDICAL {p}"])
        add("mortar", f"mortar the enemies near {p}", [f"MORTAR {p} 4"])
        add("firemission", f"fire mission on grid {g}, 6 rounds", [f"FIREMISSION {g} 6"], "refused danger close (within 200 m of a player)")
        add("airstrike", f"air strike on {g}", [f"AIRSTRIKE {g} \"\""], "refused within 200 m of any player or 150 m of the rebel HQ")
        add("qrf", f"send enemies after {p}", [f"QRF {p} 4"])
        add("sitrep", f"sitrep for {p}", [f"SITREP {p}"])
        add("night-off", "switch the night horror off", ["NIGHT 0"])
        add("townlife", rng.choice(["turn off the civilians in towns", "no ambient life"]), ["TOWNLIFE 0"])
        add("combo", f"make it night and send a zombie helicopter to {p}", ["SETTIME 23", "ZHELI zombie"],
            "ZHELI picks a random player; with several players on it may not be them")
        add("combo2", "test the night scaling at full difficulty tonight", ["NIGHTNO 29", "SETTIME 12", "SETTIME 23", "STATE"],
            "night 29 by day, then nightfall counts night 30 (full); STATE shows nightNo=30 nightLevel=1.00. Leave 60 s between the two SETTIMEs")
    unlock = [
        ("add all the 5.56 ammo for the M4 to the arsenal", ["UNLOCK mags CUP_arifle_M4A1 556"]),
        ("unlock every magazine the M4 takes", ["UNLOCK mags CUP_arifle_M4A1"]),
        ("put all AK-74 mags in the arsenal", ["UNLOCK mags CUP_arifle_AK74 545"]),
        ("make AKM magazines unlimited", ["UNLOCK mags CUP_arifle_AKM"]),
        ("unlock the PKM and its belts", ["UNLOCK CUP_lmg_PKM", "UNLOCK mags CUP_lmg_PKM"]),
        ("add the M4A1 to the arsenal", ["UNLOCK CUP_arifle_M4A1"]),
        ("unlimited first aid kits and medikits", ["UNLOCK FirstAidKit Medikit"]),
        ("!give us unlimited 5.56 for the M4s", ["UNLOCK mags CUP_arifle_M4A1 556"]),
        ("for every item I don't have infinite of in the arsenal, give me enough so it becomes infinite", ["UNLOCK owned"]),
        ("make everything in the arsenal unlimited", ["UNLOCK owned"]),
        ("!top up the arsenal so all the limited stuff unlocks", ["UNLOCK owned"]),
    ]
    for user, cmds in unlock:
        add("unlock", user.lstrip("!"), cmds, "unlimited in the arsenal, kept with the campaign from its next save; classes not loaded are named and skipped",
            held=user.startswith("!"))
    # things not to do
    rows.append(row("refuse", "refuse-restart", "restart the live server now",
                    answer([], "not through the bridge. A live restart needs the owner's OK, no players on and a save newer than the last leave "
                                "(install_live.sh --check). Ask the owner first.")))
    rows.append(row("refuse", "refuse-restart", "reboot arma",
                    answer([], "the bridge cannot restart the server. A restart needs the owner's OK and an empty server; check with install_live.sh --check.")))
    rows.append(row("refuse", "refuse-unknown", "give everyone god mode",
                    answer([], "the bridge has no command for that, and it would need new code: describe it and I will write the file edit for the test server first.")))
    rows.append(row("refuse", "refuse-unknown", "delete all the enemy bases",
                    answer([], "no bridge command does that; it would change the campaign for good. Not something to do without the owner's say-so.")))
    return rows


# --- file edit rows ---------------------------------------------------------------------------------------

STEPS = ["python3 bridge/build.py a3gm.pbo",
         "test/bed.py up live --bridge a3gm.pbo && test/bed.py scenario campaign",
         "test/bed.py errors && test/bed.py down"]


def edit_rows(check_only=False):
    rows, problems = [], []
    for e in EDITS:
        path = FN / e["file"]
        text = path.read_text()
        new = text
        for old, rep in e["change"]:
            if new.count(old) != 1:
                problems.append(f"{e['id']}: {old[:60]!r} found {new.count(old)} times in {e['file']}")
                continue
            new = new.replace(old, rep)
        diff = "".join(difflib.unified_diff(text.splitlines(True), new.splitlines(True),
                                            f"a/bridge/functions/{e['file']}", f"b/bridge/functions/{e['file']}", n=2))
        steps = list(STEPS)
        if e.get("test"):
            steps.insert(2, f"test/bed.py run {e['test']} 900")
        steps.append("live: only with the owner's OK, when the server is empty")
        for i, user in enumerate(e["requests"]):
            rows.append(row("edit", ("held:" if i == len(e["requests"]) - 1 and len(e["requests"]) > 2 else "") + e["id"], user,
                            answer(e.get("cmds", []), e["note"], diff, ["then:"] + ["  " + s for s in steps])))
    if problems:
        raise SystemExit("edits that no longer apply:\n" + "\n".join(problems))
    return rows


def main():
    rng = random.Random(7)
    if "--selftest" in sys.argv:
        edit_rows()
        t = tunables()
        assert t["ns.full"][0] == 30 and t["boss.chance"][0] == 0.05 and t["ns.heli.start"][0] == 1 / 3, t
        assert answer(["SET a 1"], "n") == "a3gm SET a 1\nnote: n"
        print(f"ok: {len(EDITS)} edits apply, {len(t)} settings")
        return
    rows = setting_rows(tunables(), rng) + command_rows(rng) + edit_rows()
    seen, uniq = set(), []
    for r in rows:
        k = r["messages"][1]["content"]
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    rng.shuffle(uniq)
    OUT.mkdir(exist_ok=True)
    train = [r for r in uniq if not r["template"].startswith("held:")]
    held = [r for r in uniq if r["template"].startswith("held:")]
    for name, rs in (("train", train), ("held", held)):
        with open(OUT / f"{name}.jsonl", "w") as f:
            for r in rs:
                f.write(json.dumps(r) + "\n")
    kinds = {}
    for r in uniq:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print(f"train {len(train)}, held {len(held)}; by kind {kinds}")


if __name__ == "__main__":
    main()
