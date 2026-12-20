# The test bed

One command, `test/bed.py`, starts a private Arma server for a test, runs scripts and packaged
tests on it, writes a report and stops it again. It never changes the live server: it reads the
live server's process list and sees its files through a copy-on-write view
(`~/chr-work/test/merged`), so everything a test writes stays in `~/chr-work/test/upper`.

```
test/bed.py up <profile> [--mod DIR | --no-mod] [--bridge PBO] [--workshop ID ...] [--localmod DIR ...] [--hc N] [--idle MIN]
test/bed.py run <file.sqf> [timeout s]
test/bed.py scenario <name> [args]
test/bed.py modcheck [--workshop ID ...] [--localmod DIR ...] [--hc N]
test/bed.py fetch ID ...
test/bed.py status | errors | report [run folder] | down | selftest
```

## Settings

Use Python 3.11 or later. Copy test/bed.example.toml to test/bed.toml or set CHR_BED_CONFIG
to another TOML file. Remove unused lines to inherit defaults. Use the same file across slots.
Unknown keys are errors. Keep the work directory separate from live files. Configure trusted
command arrays such as build = ["/path/to/build.sh"] and roads = ["python3", "/path/to/north.py", "check"].
Without a builder, pass --mod DIR or --no-mod. Missing map and Antistasi settings are created
from test/cfg with fresh passwords in the test copy. Existing settings are preserved.

| Setting | Purpose |
|---|---|
| live | Live container name, overridden by CHR_BED_LIVE |
| volume | Live files, with {live} replaced by the container name |
| work | Shared parent for slot folders |
| prefix | Test container name prefix |
| image | Local server image |
| cores | CPU set shared by all beds |
| uid | File and container user ID |
| gid | Container group ID |
| group | Host group for installed files |
| entrypoint | Image entry point, empty for native execution |
| env | Additional container environment entries |
| memory | Server memory cap |
| hc_memory | Headless client memory cap |
| port | First of four UDP ports for map profiles |
| live_port | Isolated live-copy game port |
| workshop | Workshop path inside server files |
| base_mods | Workshop item IDs used on map profiles |
| mod_folder | Mod directory name |
| mission | Map mission and terrain class |
| inspect_mission | Inspection mission and terrain class |
| bridge | Server bridge mod directory |
| framework | Server framework mod directory |
| live_config | Live settings file |
| basic | Basic server configuration |
| profiles_path | Live profile directory in the copy |
| live_name | Server profile name |
| build | Build command array, receives an output folder |
| roads | Roads check command array, emits road followed by a vertical bar and a JSON array. It is given `CHR_BED_BUILD_DIR`, `CHR_BED_BUILD_HASH` and `CHR_BED_ROADS` (the build's road file) in its environment |
| roads_plan | The plan the roads command checks, a JSON file with `roads: [{points}]` (environment variables allowed). When set, `scenario roads` refuses a plan that is not the one of the build on the bed |
| ready_when | Log texts that must appear before `up` says ready, for every start (see `--ready-when`) |
| storage | `overlay` (default) or `bind`, see "Storage" |
| log_lines | Filter for startup log lines |
| profiles.NAME | cfg names the settings file, ids lists extra Workshop items and queue_mod enables the queue mod. |

Startup prints ten elapsed durations in seconds and records them under `steps_s` in bed.json. The first includes preflight and the run stage includes preparing the container arguments.

### Storage

`overlay`: each slot sees the server's files through an overlay mount, and everything it writes goes to
`upper`. `bind`: no overlay. The parts a server writes to (settings, profiles, the bridge, the missions and
the Steam folders, about 15 MB) are copied into `plain` at each start, and the rest (the game and the
Workshop items, some 90 GB) is mounted read-only, one mount for each item. Use it where overlay mounts are
not allowed or misbehave. `fetch` refuses here: a download needs a folder it can write to. Fetch with `overlay`; the
items are found in both modes.

## Profiles

| Profile | What runs | Use it for |
|---|---|---|
| `map` | the plain test mission (`test/mission`), CUP Terrains Core, Chernarus Redux and this checkout's build of the mod; ready in under a minute | roads, ground, locations, surveys |
| `antistasi` | Antistasi Ultimate's own mission, before a campaign is started | markers, vehicle places, the route list |
| `live` | the live server's mod list, settings and bridge with a fresh copy of the live save; no network at all | anything that must be right on the real campaign: a mod update, a bridge change, a new Workshop mod |
| `inspect` | `test/inspect`, open to the LAN and Tailscale on port 2402 without a password | a person with a game client looking at the map changes |

- `up` builds the mod from this checkout and loads it. `--mod DIR` loads another build (a release
  folder with `addons/` in it). `--no-mod` leaves it out: needed when designing a location
  (`docs/LOCATIONS.md`) and for the planner's ground survey (`north.py dump`).
- `live` runs the mod and the bridge that are installed on the live server unless `--mod` or
  `--bridge` say otherwise. Every `up live` throws away the previous copy of the save and settings.
- `--workshop ID` adds Workshop items that are already on disk; `--localmod DIR` adds a mod folder
  of your own. `--hc N` starts real headless clients (not with `map`: its mission has no slot).
- `live` takes the mod lists (`-mod` and `-serverMod`) from the live server's command line, and from the last
  start in its log when it is stopped.
- `--servermod DIR` loads a mod folder of your own on the server only (`-serverMod`), as `@a3gm` is; clients
  never see it. `status` prints what each container was started with.
- `--ready-when TEXT` (may be repeated) and `--ready-var NAME` make `up` wait until the text is in the log, or
  the variable is true, for at most `--ready-timeout` seconds (300). For an addon that goes on working after
  the mission has started. When the time is over `up` fails and names what is missing; the server stays up.
- `--preinit FILE` runs a script on the server before any other addon's preInit, for settings an addon reads
  at that moment. `--preinit-all FILE` also runs it on the headless clients.
- `--clear-var NAME` and `--clear-prefix PREFIX` (both may be repeated) empty variables in the copied
  `profileNamespace` before the addons start, so a test does not inherit what an addon stored on the real
  server. Only the test copy is changed. `bed.json` keeps the names.
- One test server per bed; `up` refuses a second (see "More than one bed"). It runs on cores 0-4 and 10-14 only (the live
  server owns the others) and **stops itself after 20 minutes without a command** (`--idle MIN`
  changes that for one run). `down` stops it at once and unmounts the view.

## Scripts

Use `test/bed.py run <file.sqf | -> [timeout s] [--label NAME]`. For example,

```sh
test/bed.py run - --label count_units <<'E'
["n", count allUnits] call CHRT_out;
["verdict", ["units present", count allUnits > 0, format ["count %1", count allUnits]]] call CHRT_out;
true
E
```

A verdict takes a name, a Boolean and a message. Avoid double quotes inside either string
because SQF doubles them and the JSON reader treats that as a failed, malformed verdict.
A failed verdict exits with code 3. Returning nothing takes precedence and exits with 2.
Reports link to the submitted source in `scripts/`. Keep secrets out of scripts and labels.
A timeout preserves partial output and errors. The script can still run until you stop the bed.

`bed.py run file.sqf` (and `tools/run_sqf.py`, the same thing) runs a script on the server and
prints one line per `[tag, data] call CHRT_out`, then `done|...` with the script's last value.

- Output of any length comes back whole (it is logged in parts and joined).
- Comments are removed before the script is compiled, also at the end of a line.
- A script that does not compile, or ends without a value, makes the command fail and shows the
  engine's error. End a script with a value, for example `"ok"`.
- Script errors logged while it ran are printed as `ERROR:` lines unless they are on the profile's
  known list, `test/known_errors/<profile>.txt` (one piece of text per line).
- Arguments: `bed.py run probe.sqf -- 4500 9600 vill_x` puts `[4500, 9600, "vill_x"]` in `_this`;
  `--json VALUE` gives any JSON value. The report shows them. Never build a script by pasting values into it.
- `--follow` prints rows as they come (also `scenario NAME ... --follow`); `--out FILE` writes them to a file,
  one JSON pair a line.
- `--hc N` runs the script on headless client N instead of the server: for what a client has of its own
  (local units, its copy of a variable).
- A script that stops on an error of its own ends the command at once with exit code 4 and the error, instead
  of waiting for the timeout. An error of another addon does not. `--no-stop` waits all the same;
  `--stop-on-error` stops at any new error.
- `bed.py lint FILE ...` finds unclosed brackets, quotes and missing semicolons without a server. With
  `--compile` the running bed compiles the files too (nothing is executed).
- `bed.py log PATTERN [--hc N] [--tail N]` searches this bed's server log, or a headless client's.
- `bed.py gm ACTION [ARG ...]` sends a command to the bridge of the live copy and prints its answer. The
  spool folder is `gm_spool` in the slot's folder; any program of yours may drop command files in its `inbox`.
- `bed.py errors` lists every script error since the start, with a count, new ones first.

How the command queue works is described in `test/mission/init.sqf`.

## Packaged tests

Run campaign on an unchanged live copy first. The save stores support in order, without
town names. The clean baseline records that order for comparing changed builds by name.
New towns are listed. A missing town, a changed value or an unknown order when the count
changes fails the check. If the game approximates support after a count change, investigate
the differences before accepting the build.

Campaign waits for less than 5% change in unit count over 20 seconds, up to three minutes,
then measures 30 frame rates two seconds apart. The verdict includes the mean, minimum
and unit counts at both ends. A run that never settled is marked.


`bed.py scenario` lists them. Each prints `PASS` or `FAIL` with what it found, and goes into the
report. `bed.py verdicts [run folder] [--name START] [--failed] [--json | --markdown]` prints them again as a
table, for an issue or another program.

Heights are metres above sea level. Where a height may be left out, the ground is meant.

| Scenario | Profile | What it does |
|---|---|---|
| `drive PLACE PLACE [--snap M] [--class C ...] [--limit S] [--one-way] [--hc] [--facing-away] [--behaviour B] [--passenger] [--max-off S]` | any | AI drives a car and a truck between the two road points, **both ways**. Records position, speed, on a road or not (more than 20 m from any road counts as off) and damage every second; on a failure, what the vehicle stood against and which parts broke. Draws the paths. The driver is **alert** (`AWARE`, what a squad's driver is) unless `--behaviour CARELESS|SAFE|COMBAT` says otherwise: a careless driver keeps to roads best, a combat driver goes straight across country wherever the road is a detour. `--passenger` puts a leader in a cargo seat who gives the driver a move order (a player riding in the back). Fails if the vehicle does not arrive, or leaves the road for more than 15 s in one stretch (`--max-off`; not judged in COMBAT). `--hc` hands the vehicle to a headless client, where a garrison's vehicles are simulated on the live server. `--facing-away` makes it turn round first (dead ends). Several drives on different roads can run at the same time (start them as separate commands). |
| `routes PLACE PLACE [PLACE ...] [--snap M] [--behaviour B ...] [--max-off M]` | any | The route the game itself plans for a car between every two of the places, each way, **without driving** (`calculatePath`), for SAFE, AWARE and COMBAT: length, metres more than 20 m from any road, longest such stretch. Minutes for 30 legs. Shows a missing road link or a detour that drivers will cut before any drive test does; fails on a stretch over 60 m for SAFE or AWARE. One picture per behaviour. |
| `steer X1 Y1 X2 Y2 [X3 Y3 ...]` or `steer --file FILE` `[--class C ...] [--speed 40] [--one-way] [--floor-tol 1.0] [--max-damage 0.05]` | any | Drives a car and a truck along **this very line**, without the route planner (`setDriveOnPath`). Shows that a deck, pier or ford can be driven, not that AI will choose it. Fails when it does not arrive, takes damage, or drops more than `--floor-tol` below the heights in the file. Without heights the vehicle starts on the topmost surface: under a roof or in a tunnel, give them. |
| `walk X1 Y1 X2 Y2 [--z1 H --z2 H] [--limit S] [--one-way] [--behaviour B] [--trace]` | any | A soldier stands where he was put (within 1 m, alive), then walks there and back. A captive civilian that cannot be hurt, so a running campaign does not react to him. "Never moved" means the game found no way. `--trace` lists what is under his feet and where that changes. |
| `walkable X1 Y1 X2 Y2 [--z1 H --z2 H] [--step 0.45] [--drop 3] [--grid 0.5] [--margin 30]` | any | Is there a way on foot by the shape of the surfaces, decks above each other included? On a failure: how near it gets and what stops it. Draws the reachable area. No ladders, no doors opened, no vaulting, no test of width: a pass means no step, gap or wall stops a walker. |
| `doors --door X1 Y1 X2 Y2 [--door ...] [--z H] [--min-width 1.0] [--max-step 0.15]` | any | The way through a doorway, given a point on each side: holes in the floor, the largest step, the smallest free width, anything across it. The building's doors are opened for the measurement. |
| `ladder X Y [--z H]` | any | Every ladder with an end within 5 m, up and down. It uses the engine's ladder action on an AI soldier; a player's action menu needs a game client. |
| `drop X Y [X Y ...] [--floor H]` | any | Where a soldier ends when a script creates or moves him "on the ground" there, by `createUnit`, `setPos`, `setPosATL` and `setVehiclePosition`: on the roof, on a floor, or on the ground below. |
| `ground FILE [--tol 0.1] [--sample N [--seed S]]` | any | Heights in a file (`x y height` lines or JSON) against the server's terrain at that moment. Terrain only, not objects. |
| `onground FILE [--within 2] [--ignore CLASS,...] [--mine PREFIX]` | any | What stands on the points of a file: the map's and anyone's objects and roads. Fails when there is anything. |
| `look X Y Z --at X Y Z [--fov 70] [--size 160x90] [--out FILE]` | any | A rough picture from a point, made of rays: shapes and gaps, no textures. People are red, flags blue, trees green, stone and towers brown; else grey: the map's objects, orange: added ones. `--size 480x270` is sharp enough to judge a place. Map objects more than 1 km away may be missing. |
| `topdown X Y R [--step 1] [--forbid C,...] [--allow C,...] [--cover C,... [--outline FILE]]` | any | What is hit first from straight above, as counts and a picture. Fails on a forbidden thing, on one that is not allowed, and on a point not covered. |
| `site MARKER ... [--from X Y ...] [--where] [--floor H]` | `live`, after `campaign` | A stand-in rebel is put on land 100 m from each site (or at `--from`: one place for all, or one for each) so Antistasi spawns its garrison. Counts the site's **own** men, by the marker name Antistasi writes on each (`markerX`); vehicles and flags. Fails on men in the air (more than 3 m above any surface: a guard in a tower is not in the air), under the ground or in the water, and on gear in the water. `--where` says what each man stands on; `--floor` fails men below that floor. |
| `furniture FILE [--tol 0.06] [--keep] [--built VARIABLE]` | any | Builds the pieces of a file from `interiors/tools/furnish.py emit` in their buildings and looks: is each piece there (a wrong model path gives nothing, without an error), does each standing one touch a surface, is every place for men in the buildings around still free. `--keep` leaves the pieces standing, for `look`. `--built` makes nothing and looks at the last objects of the list in that mission variable, where the mod under test has built the same file: each must also be where the file says. See [interiors/README.md](../interiors/README.md). |
| `town NAME ... [--seconds 120] [--list NAME]` | `live`, after `campaign` | A town as when a player comes near: civilians, traffic, armed men, frame rate, and what is left a minute later. Antistasi looks for real players only when it spawns civilians, so the test starts the town's civilian spawners itself, as `fn_distance.sqf` does. `--list` names an addon's own global list of players, to which the stand-in is added. |
| `markers MARKER [MARKER ...] [--point NAME X Y ...]` | `live`, after `campaign` | How Antistasi sees sites: its lists, side, garrison list, vehicle places, neighbours, overlaps with each other, which wake together, and which site a point belongs to. |
| `landing [MARKER ...]` | `live`, after `campaign` | Where Antistasi's fast travel puts a player at a site, from 12 directions; without names every site but roadblocks. Fast travel sets him on the **terrain**, so over ground dug out for a sewer or cellar he ends up under the streets. Fails when more than a quarter of the landings are on dug-out ground with a floor above. A base that is underground on purpose (`outpost_39`) fails too. |
| `standin X Y [--minutes 3] [--side S] [--move X Y] [--list NAME]` | any | A stand-in player at a place: who and what appears within 500 m, every 15 seconds. |
| `campaign` | `live` | Loads the copy of the live save and compares with it: towns and their support, rebel money, sites, headless clients, new script errors. Saves the result as the baseline for `modcheck` when nothing was added. **Towns** compares the towns of the save; new ones are named and do not fail. The save holds support by position, without names, and Antistasi drops all of it when the number of towns changes. A mod that puts it back must add its towns after all others; with a new town in between, towns get a neighbour's values and the check fails. **Sites** are counted by kind. Antistasi sets roadblocks at random roads on every load (`controls`), so only that number may differ; fewer of any other kind than in the baseline fails. |
| `fps [--minutes 2] [--at X Y] [--load N] [--against no-mod] [--min-ratio 0.9]` | any | Average frame rate. `--against no-mod` then starts the same bed without the mod under test, measures again, and starts the first one again. With no client connected the engine holds about 30 frames/s whatever the mod costs, so use `--hc 1` (not possible on `map`); the server's own limit is 50, and `--load N` adds N walking civilians to get below it. |
| `soak MINUTES` | any | Frame rate, unit count and memory every 30 seconds. Run `site` first to have garrisons standing. |
| `roads [--max-height-error 0.5]` | `map` | The configured check of every road the mod adds: ground height, loose road ends, trees and objects in the roadway. The default limit is half a metre because good roads of this map measure 0.16 to 0.34 m. Names the plan and the build that were checked. |

A `PLACE` is `X Y`, a marker or a town name. `drive` and `routes` move it to the nearest road when that is
within `--snap` (30 m; 0 leaves it where it is) and refuse it otherwise: a place in a field measures the field.

A **stand-in** is a soldier with Antistasi's `spawner` variable set to true, which wakes sites as a player does.
It is made captive, cannot be hurt, and is deleted at the end. It is not a client: nothing that runs on a
player's machine (actions, menus, effects) is tested by it.

Rays (`look`, `topdown`, `doors`, `walkable`) only hit map objects whose shape the server has loaded. It loads
them when something asks for them, so these tests list the objects of the area first. Do the same in scripts
of your own: `nearestTerrainObjects [[x, y], [], radius, false, true]` before `lineIntersectsSurfaces`.

### Survey and floor plans

- `bed.py survey X Y HALF [--grid 4] [--objects] [--roads] --json FILE` writes the ground of a window as the
  server has it: heights (rows from south to north), terrain objects, roads, the profile and the mods.
- `bed.py scan CLASS [CLASS ...] [--grid 0.2] --out DIR` writes a floor plan of each class, in its own frame:
  floor heights, walls one metre above the floor, openings (where the floor's edge has no wall within 0.4 m)
  with place, width and direction, and a picture. A floor that runs on outside the walls counts as open there.

`layer.py drive` is the same as `scenario drive`. `layer.py walk`, `check`, `fps` and the survey
tools are unchanged and use the same server.

## Is a mod safe to add? `modcheck`

Modcheck compares one-minute averages and flags unit counts that differ by more than 10%.
Only a clean live load updates the baseline. A mod, bridge or added Workshop or local mod leaves it unchanged. The next check rebuilds older baselines with unknown provenance.

```
test/bed.py fetch 1234567890                     # download into the test copy only
test/bed.py modcheck --workshop 1234567890       # or --localmod <folder>
```

`modcheck` starts the `live` profile twice: once as it is (skipped when a baseline for the present
live mod list exists) and once with the mod. It loads the campaign both times and compares. The
verdict is "DO NOT ADD as it is" when the mod brings a new script error, a missing dependency
(`requires addon`), a campaign that does not load, or a frame rate more than a fifth lower. Other
new load warnings, start time and load time are listed but do not decide.

`modcheck --classes FILE` (a JSON list of class names and model paths) says which exist, and which addon each
comes from; exit code 1 when one is missing. It asks the bed that is up, or starts the `live` profile
(`--profile NAME` for another) and stops it again.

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

Pictures are drawn by `tools/draw.py` from data (heights, roads, traces). They are not views from
the game. `tools/draw.py profile <road id> <out.png>` draws a planned road's long profile: old
ground, new ground, road.

## More than one bed

Use `test/bed.py status --all` to see all slots in order, or add `--json` for programs.
The last column counts commands with new script errors. Use `test/bed.py report --all` to
write `~/chr-work/runs.html`, newest first, including runs that ended without a report.
Keep the run folders beside the index so the relative links work.

Each server has a 24 GB cap and each headless client a 12 GB cap. All beds share the
same CPU set. There is no combined limit. Four map beds used about 44 GB including the
live server on 16 December 2026, at roughly 30 frames/s each. The map project's older
`tools/draw.py` removes every 1 in a slot number, so check its path for slots 10 and above.

`CHR_BED_SLOT=2 test/bed.py ...` (or any positive integer without leading zeros) is a second bed beside the first: its own test copy (`~/chr-work/test2`),
container (`chrtest2`), state and run folders. Everything that calls `bed.py` (`tools/run_sqf.py`, `north.py check`,
`layer.py`, `snow.py`) follows the variable. For work that runs at the same time, such as map checks on the `map`
profile while a live-copy run tests a bridge build. `inspect` is slot 1 only (it binds host ports). Each bed stops
itself when idle; stop it yourself when the test ends.

## After a crash or a reboot

Run `test/bed.py doctor` to list each slot's state, containers, mount, stale commands
and watcher. Add `--fix` to clean inactive slots. Startup also clears stale state.
The append-only steps.log in each slot records container removal, mount changes and
upper-layer cleanup. If unmount fails, leave the merged folder in any open terminal,
close files and retry down. State remains available until the unmount succeeds.

## Rules

Only one slot may run the live profile. The shared live.lock records its slot, container
and start time. Use status from any slot to find the holder and down on that slot to release it.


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
