# The test bed

One command, `test/bed.py`, starts a private Arma server for a test, runs scripts and packaged
tests on it, writes a report and stops it again. It never changes the live server: it reads the
live server's process list and sees its files through a copy-on-write view
(`~/chr-work/test/merged`), so everything a test writes stays in `~/chr-work/test/upper`.

```
test/bed.py up <profile> [--mod DIR | --no-mod] [--bridge PBO] [--workshop ID ...] [--localmod DIR ...] [--hc N] [--idle MIN]
test/bed.py run <file.sqf | -> [timeout s] [--label NAME]
test/bed.py scenario <name> [args]
test/bed.py modcheck [--workshop ID ...] [--localmod DIR ...] [--hc N]
test/bed.py fetch ID ...
test/bed.py status [--all [--json]] | doctor [--fix] | errors | report [run folder | --all] | down | selftest
```

## Settings

Python 3.11+ reads [bed.example.toml](../test/bed.example.toml) as defaults.
Put overrides in `test/bed.toml` or point `CHR_BED_CONFIG` at a TOML file.
Use the same work folder and live container across checkouts. Unknown keys stop startup.

| Key | Purpose |
|---|---|
| `live`, `volume` | Container name and lower layer path. `CHR_BED_LIVE` overrides the name and `{live}` expands in the path. |
| `work` | Parent of the slot folders, live.lock and runs.html |
| `image`, `entrypoint`, `env`, `fetch_env` | Docker image, emulator or empty string, environment list and extra fetch variables |
| `uid`, `gid`, `group` | Numeric container IDs and host file group |
| `cores`, `memory`, `hc_memory` | CPU set and server and client limits |
| `port`, `live_port`, `ignore_interfaces` | First UDP port, isolated server port and interface exclusion regex for inspect |
| `base_mods`, `mod_folder` | Workshop ID strings and local mod directory name |
| `mission`, `inspect_mission` | Packed mission names, including terrain suffix |
| `log_lines` | Regex selecting startup messages |
| `build` | Argument list such as ["/path/build.sh"]. The bed appends the destination. |
| `roads` | Argument list such as ["python3", "/path/north.py", "check"]. Expects road followed by a pipe and a JSON array per road. |
| `[profiles.NAME]` | Override `cfg`, `ids` and `queue_mod` per built-in profile. |

A fresh slot installs missing map and Antistasi settings from `test/cfg` with
random passwords. Existing copies remain intact. Update them if changing mission names.
The optional map project's `tools/draw.py` adds pictures. Without it the checks still run.
Set `roads` to enable the road check.

## Profiles

| Profile | What runs | Use it for |
|---|---|---|
| `map` | the plain test mission (`test/mission`), CUP Terrains Core, Chernarus Redux and the optional mod; ready in under a minute | roads, ground, locations, surveys |
| `antistasi` | Antistasi Ultimate's own mission, before a campaign is started | markers, vehicle places, the route list |
| `live` | the live server's mod list, settings and bridge with a fresh copy of the live save; no network at all | anything that must be right on the real campaign: a mod update, a bridge change, a new Workshop mod |
| `inspect` | `test/inspect`, open to the LAN and Tailscale on port 2402 without a password | a person with a game client looking at the map changes |

- For map, antistasi and inspect, choose `--mod DIR` (a folder containing addons/),
  `--no-mod` or a configured build command.
- `live` runs the mod and the bridge that are installed on the live server unless `--mod` or
  `--bridge` say otherwise. Every `up live` throws away the previous copy of the save and settings.
- `--workshop ID` adds Workshop items that are already on disk; `--localmod DIR` adds a mod folder
  of your own. `--hc N` starts real headless clients (not with `map`: its mission has no slot).
- One test server per bed; `up` refuses a second (see "More than one bed"). It runs on cores 0-4 and 10-14 only (the live
  server owns the others) and **stops itself after 20 minutes without a command** (`--idle MIN`
  changes that for one run). `down` stops it at once and unmounts the view.

## Scripts

```sh
test/bed.py run - --label units <<'E'
["n", count allUnits] call CHRT_out;
["verdict", ["units present", count allUnits > 0, format ["count %1", count allUnits]]] call CHRT_out;
true
E
```

The default label is the file name or `stdin`. Each command saves its original source
under `scripts/001-label.sqf` and links it from the report. Avoid secrets in scripts.
Use `["verdict", [name, boolean, text]] call CHRT_out` for each check.
Avoid double quotes inside strings because SQF doubles them and JSON expects backslash escapes.
A malformed verdict counts as a failure. Exit 3 means a failed check and exit 2 means no return value.
The report distinguishes success, no result, timeout, stopped server and oversized input.
Partial rows survive timeouts. Use `down` then `up` to stop a script that outlives its timeout.


`bed.py run file.sqf` (and `tools/run_sqf.py`, the same thing) runs a script on the server and
prints one line per `[tag, data] call CHRT_out`, then `done|...` with the script's last value.

- Output of any length comes back whole (it is logged in parts and joined).
- Comments are removed before the script is compiled, also at the end of a line.
- A script that does not compile, or ends without a value, makes the command fail and shows the
  engine's error. End a script with a value, for example `"ok"`.
- Script errors logged while it ran are printed as `ERROR:` lines unless they are on the profile's
  known list, `test/known_errors/<profile>.txt` (one piece of text per line).
- `bed.py errors` lists every script error since the start, with a count, new ones first.

How the command queue works is described in `test/mission/init.sqf`.

## Packaged tests

Campaign compares saved support by town name using garrison order. New towns
are listed separately. Missing towns and changed support still fail.
Custom mod and bridge replacements cannot update the live baseline.

Checked against [Antistasi Ultimate 0b25295](https://github.com/SilenceIsFatto/A3-Antistasi-Ultimate/tree/0b252958efd89a6c2b0acdbacbd38377cbff1887/A3A/addons/core/functions).
`init/fn_getCityData.sqf` reads world config order, so additions can appear anywhere.
`init/fn_initZones.sqf` appends cities to markers. `Save/fn_saveLoop.sqf` saves
support in city order and garrison names in filtered marker order. The check uses
the surviving town names in that saved order and rejects inconsistent lengths.
`Save/fn_loadStat.sqf` can approximate support when the count changes. In that case
an actual difference still fails. Verify this behavior with the deployed mod and save.

`bed.py scenario` lists them. Each prints `PASS` or `FAIL` with what it found, and goes into the
report.

| Scenario | Profile | What it does |
|---|---|---|
| `drive X1 Y1 X2 Y2 [--class C ...] [--limit S] [--one-way] [--hc] [--facing-away] [--behaviour B] [--passenger] [--max-off S]` | any | AI drives a car and a truck between the two road points, **both ways**. Records position, speed, on a road or not (more than 20 m from any road counts as off) and damage every second; on a failure, what the vehicle stood against and which parts broke. Draws the paths. The driver is **alert** (`AWARE`, what a squad's driver is) unless `--behaviour CARELESS|SAFE|COMBAT` says otherwise: a careless driver keeps to roads best, a combat driver goes straight across country wherever the road is a detour. `--passenger` puts a leader in a cargo seat who gives the driver a move order (a player riding in the back). Fails if the vehicle does not arrive, or leaves the road for more than 15 s in one stretch (`--max-off`; not judged in COMBAT). `--hc` hands the vehicle to a headless client, where a garrison's vehicles are simulated on the live server. `--facing-away` makes it turn round first (dead ends). Several drives on different roads can run at the same time (start them as separate commands). |
| `routes X1 Y1 X2 Y2 [X3 Y3 ...] [--behaviour B ...] [--max-off M]` | any | The route the game itself plans for a car between every two of the places, each way, **without driving** (`calculatePath`), for SAFE, AWARE and COMBAT: length, metres more than 20 m from any road, longest such stretch. Minutes for 30 legs. Shows a missing road link or a detour that drivers will cut before any drive test does; fails on a stretch over 60 m for SAFE or AWARE. One picture per behaviour. |
| `roads` | `map` | `tools/north.py check`: ground height, loose road ends, trees and objects in the roadway of every road this mod adds. |
| `site MARKER ...` | `live`, after `campaign` | A stand-in rebel is put next to each site so Antistasi spawns its garrison: soldiers, vehicles, flag, and anyone in the air or under the ground. |
| `campaign` | `live` | Loads the copy of the live save and compares with it: number of towns, each town's support, rebel money, sites the save does not know, headless clients, new script errors. Saves the result as the baseline for `modcheck` when nothing was added. |
| `soak MINUTES` | any | Frame rate, unit count and memory every 30 seconds. Run `site` first to have garrisons standing. |

`layer.py drive` is the same as `scenario drive`. `layer.py walk`, `check`, `fps` and the survey
tools are unchanged and use the same server.

## Is a mod safe to add? `modcheck`

```
test/bed.py fetch 1234567890                     # download into the test copy only
test/bed.py modcheck --workshop 1234567890       # or --localmod <folder>
```

`modcheck` starts the `live` profile twice: once as it is (skipped when a baseline for the present
live mod list exists) and once with the mod. It loads the campaign both times and compares. The
verdict is "DO NOT ADD as it is" when the mod brings a new script error, a missing dependency
(`requires addon`), a campaign that does not load, or a frame rate more than a fifth lower. Other
new load warnings, start time and load time are listed but do not decide.

`fetch` uses the server's own SteamCMD and its saved login inside the test copy. It needs the
internet and does not touch the live server's files. The bed must be down; it mounts the test copy
for the download and unmounts it again.

What it cannot tell: whether the mod works for players (it needs a game client), and anything that
only shows in a long session.

## Reports

Every `up` makes a run folder, `~/chr-work/test/runs/<time>-<profile>/`:

- `report.html`: one file with the checks, speed numbers, script errors (new ones marked), the
  commands run and the pictures. Written by `bed.py report` and by `down`.
- `out.jsonl`: the full output of every command. `commands.jsonl`, `verdicts.jsonl`: the rest.
- `~/chr-work/test/runs/index.html` lists all runs.

## More than one bed

Use any positive decimal slot without leading zeros. Slot 1 uses `test` and
`chrtest`. Slot 7 uses `test7` and `chrtest7`. Only slot 1 supports inspect.
One slot at a time can hold the live profile. Check `status` for its owner.
Stopping that slot releases it. Startup can reclaim a dead holder's lock.

By default each server is capped at 24 GB and each headless client at 12 GB.
All share the CPU set and there is no combined budget. In the original trial
four map beds used about 44 GB including the live server at about 30 FPS per bed.

`status --all` shows current checks, errors, last command and resources by slot.
Add `--json` for machine-readable data. `report --all` builds `<work>/runs.html`
with relative links and generates missing run pages. Run `report` to refresh a current page.

## After a crash or a reboot

Use `doctor` to inspect state, containers, mounts, watchers and stale command markers.
Use `doctor --fix` to clean stopped slots. It skips running servers.
Starting a stopped slot also clears leftovers, including old headless clients.
If unmount fails, close shells and files under merged, then retry `down`.
The state file stays in place until unmount succeeds.

## Rules

- Each slot appends and syncs `steps.log` at step start and end. Check the last
  entry after a reset. Startup prints ten durations in seconds and stores them
  under `steps` in `bed.json`. Capture these before stopping the bed.
- Keep the lower layer stable. Read the [storage proposal](STORAGE.md) before using
  a changing live volume. Stop all beds before updating game or Workshop files.

- Never test on the live server. Never stop, restart or `docker exec` into the live container
  for a test.
- Stop the test server when the test ends (`down`); the idle stop is the safety net, not the plan.
- Do not delete files in `~/chr-work/test/upper` while the view is mounted: `bed.py` does that
  itself, unmounted.
- Lines with passwords from the server settings are never printed by `bed.py`; keep it so.

## A game client on the server host (trial, 2026-12-15)

Everything above runs without a game client, so nothing is ever *seen*. A time-boxed trial tested
whether the host (ARM, NVIDIA GB10, driver 620) can run the Windows game in a container. Result:
**the graphics path works; the game itself was not tried**, because the next step needs the
owner's Steam login.

| Step | Result |
|---|---|
| Graphics card visible in a container | yes |
| ARM Vulkan demo drawn to a file on a virtual display | yes |
| x86 Vulkan demo under FEX | yes (through FEX's Vulkan bridge); x86 OpenGL on the virtual display fails, so Vulkan is the path |
| Windows Direct3D 11 program under Wine 9.0 + DXVK 2.4.1 under FEX | yes, frame saved as a picture. DXVK 3.2.1 refuses the card under Wine 9.0; a current Proton was not tried |

Also found: others report Steam with Proton 10 under FEX on this machine type; no report of Arma 3
on ARM; on x86 Linux Arma 3 runs well under Proton; the native Linux port stopped at 1.82 and
cannot join a current server.

Not tried, most likely next blockers first: the Steam client under FEX in a container, Proton
instead of plain Wine, Arma's launcher, sound and input. Whether a second login of the account
disturbs the server's saved SteamCMD login is unknown.

To go on, the owner logs the Steam client in once inside the trial container (password and Steam
Guard code typed by the owner, in a Steam folder of its own, never the server's), then about
70 GB of game and mods are downloaded. Files of the trial: `~/chr-work/client-trial` (steps in
`steps/`, pictures in `out/`), image `client-trial:1`.

## Terrain editing mods (Deformer)

Deformer (Workshop 2822758266, by Greenfist) and its patch Deformer Extended (3854088992) are ground
brushes for the Eden editor: raise, lower, smooth, flatten; the patch adds rectangle and path
selections, "set to a height above sea level", "protect outside" and "restore original height".
They need a game client in Eden. The test bed has none, so on the test bed they are only loaded and
read; the sculpting is done by the owner on a PC and the result is imported.

Checked 2026-12-16 on slot 3 (`up map --workshop 2822758266 3854088992`): both load on the
dedicated server with this mod, 0 script errors, no missing addon. They need nothing else: Deformer
asks for base-game addons only (`3DEN`, `A3_3DEN`, `A3_UI_F`, `A3_Data_F`,
`A3_Structures_F_Mark_VR_Shapes`), the patch asks for `GF_Deformer`. No CBA, no 3den Enhanced. To
turn terrain objects (trees, houses) into editor objects Deformer needs them placeable in Eden,
which is a different matter and not needed for heights.

What Deformer does with an edit:

- It saves into the scenario's `mission.sqm`, scenario attribute `GF_deformString` (category
  `GF_deformMission`): the letter `x`, then `[[gx, [gy, h, h, ...], [gy, h, ...]], ...]`. One entry
  per grid column, runs of heights (metres above sea level, two decimals) going north from grid row
  `gy`. Grid numbers are cells of the map's height grid: 4 m on Chernarus Redux, the same grid as
  `addons/north/data/terrain.sqf`. One text, not compressed further; Deformer warns near 10 million
  characters. `GF_deformObjects` beside it lists terrain objects it has hidden.
- In a mission on a dedicated server it reads that attribute after mission start
  (`GF_fnc_deformSet`, postInit, server only), calls `setTerrainHeight` in lots of 10,000 points and
  puts objects standing on the changed ground back. The game engine sends the new ground to every
  player, late joiners too. Players do not need the mod. It only reads the running mission's own
  `mission.sqm`, so on a mission saved without Deformer it does nothing (seen: one log line, no
  change).
- Its brushes cannot be called without the editor: they read the editor camera, the toolbar and
  the brush settings. Only its packing and unpacking of the list run anywhere. `tools/north.py`
  gains nothing from loading the mod on the server.

Both mods are in the test copy of beds 1 and 3 (`--workshop 2822758266 3854088992`). So the mod is not needed on the live server. A hand-made edit goes into this mod's own ground data:

1. On the PC: load Deformer, Deformer Extended, Chernarus Redux and this mod; open Eden on
   Chernarus Redux; Shift+Y opens the toolbar; sculpt; save the scenario with "binarize the
   scenario file" off (a binarized file is read too).
2. Send the scenario's `mission.sqm` (Documents/Arma 3/missions/<name>.chernarusredux/), or the
   text of Deformer's "export SQF" button saved as a file.
3. `tools/deformer.py import mission.sqm edit.json` writes `[[x, y, height], ...]` in metres on the
   4 m grid and prints the count, the area and the height range. `tools/deformer.py selftest`.

Not done yet: `north.py plan` does not read such a file. The points have to be merged into
`terrain.sqf` after the planner's own roads and sites (the edit wins where both touch a point), and
objects on the changed ground need the same care the planner gives its own changes. Up to v0.4.0
Eden shows the map's old ground (this mod's ground comes at mission start); from v0.5.0
`fn_editor.sqf` puts it into the editor view too. Either way sculpt beside our roads and sites, not
on them: when a scenario is opened both mods set their heights and the later one wins where they
share a point (order not tested).
