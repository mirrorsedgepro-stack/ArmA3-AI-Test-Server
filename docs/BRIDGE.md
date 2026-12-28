# The A3GM bridge

The bridge is a server-side Arma 3 addon (`bridge/`, packed as `a3gm.pbo`) plus a small native extension
(`a3gm_x64.so`). It lets a program outside the game (the Game Master, a test, a person at a shell) give the
running Antistasi campaign commands such as "make it night", "send a helicopter" or "what is the server doing",
and read back one result line for each.

```
writer ──► <spool>/inbox/<time>-<id>.cmd ──► a3gm_x64.so ("poll") ──► fn_init.sqf poll loop ──► action
                                                                                              │
                         arma.log / docker logs ◄── A3GM|done|<id>|<ACTION>|ok|<detail> ◄─────┘
```

* A command file holds one line in SQF array form: `["<id>","<ACTION>",[<args>]]`.
* The extension reads `$A3GM_SPOOL/inbox` (default `/arma3/gm_spool`) and hands the oldest file to the game.
* The game runs only actions on its whitelist (`A3GM_actions`), each in its own script, and logs
  `A3GM|done|<id>|<ACTION>|ok|<detail>` or `A3GM|done|<id>|<ACTION>|fail|<reason>`.
* Until the campaign has loaded (Antistasi loads it when the first player joins) only `SAY`, `GRIDINFO`,
  `MAPEXPORT` and `MEMBERS` run; everything else answers `fail|the campaign hasn't started yet`.
  A text argument that starts with `@` (an `@<grid>` stand-in for a player) is let through for tests.

## Sending a command: `bridge/a3gm.py`

```
bridge/a3gm.py --container chrtest STATE                  # the test server
bridge/a3gm.py --spool /path/to/spool TIMESPEED 4          # a server whose spool you can write
bridge/a3gm.py --container chrtest SET ns.full 20
bridge/a3gm.py --container chrtest ZHELI zombie
```

Arguments: `4` and `0.5` are numbers, `true`/`false` booleans, `[..]` a JSON array, anything else text.
It prints the result (`ok|...` exit 0, `fail|...` exit 1; exit 2 when no result came within `--timeout`, 30 s).
`--selftest` checks the argument encoding without a server.

Every action that takes a number also takes it as text (`"4"`), because some senders (OVERLORD's typed
commands) send every argument as text. Map grids and Steam ids must arrive as text: `a3gm.py` sends whole
numbers of four or more digits that way, so `065123` keeps its zero.

## Building

```
python3 bridge/build.py a3gm.pbo              # the addon: config.cpp + every functions/*.sqf
python3 bridge/build.py a3gm.pbo --so out/    # also compile a3gm_x64.so (needs Docker, debian:trixie amd64)
```

`build.py` packs every `.sqf` in `functions/`, tracked or not: keep drafts out of that folder.
To try a build on the test server: `test/bed.py up live --bridge a3gm.pbo`, then `test/bed.py scenario campaign`.

## Commands

`<player>` is a player's name as the game shows it; `""` means "the caller is not a player / pick one".
`<grid>` is a map grid as `mapGridPosition` gives it (6 digits) or longer (8, 10). `<id>` is the caller's own
id for a support call, so later lines (`A3GM|support|<kind>|<id>|<stage>|...`) and `CANCEL` can name it.

### Reading the server

| Action | Arguments | Result |
|---|---|---|
| `STATE` | – | `date=..;night=0/1;sunOrMoon;timeSpeed;nightNo;nightLevel;overcast;fog;rain;players;standins;fps;units;zombies;crates;zheliBusy;bossBusy;campaign;money;hr` |
| `STATUS` | – | battlefield snapshot for the Game Master: players with grids, HQ, enemy strength |
| `SITREP` | `<player>` | the caller's area, every player, the active missions (sections joined by `##`) |
| `INTEL` | `<player>` | intel for a conversation with that player |
| `GRIDINFO` | – | `mapGridPosition` at known positions (the map's grid convention) |
| `MAPEXPORT` | – | `A3MX|...` lines: tree density, roads, buildings |
| `TUNE` | `[prefix]` | every setting (or those starting with prefix): `name=value (default d, min..max): text;...`; values only (`ns.pertown=20>35;...`) when that is longer than one log line |

### Other game modes

The bridge is written for Antistasi and its addon does not load without it. `python3 bridge/build.py --generic a3gm.pbo`
packs the same files with `config_generic.cpp`: no Antistasi needed, and only the settings, the command loop and
`fn_alive.sqf` start. It answers `A3GM|ready` at once (there is no campaign to wait for). `STATE`, `SETTIME`, `TUNE`,
`SAY`, `GRIDINFO` and `MAPEXPORT` work as above; actions that need Antistasi fail or do nothing. On the test bed:
`test/bed.py up <profile> --servermod <dir with addons/a3gm.pbo and a3gm_x64.so>`, then
`bridge/a3gm.py --container <name> ALIVE`.

| Action | Arguments | Result |
|---|---|---|
| `ALIVE` | – | on an ALiVE mission: `date;profiles=WEST:n,EAST:n,GUER:n,CIV:n;men;spawned;opcom=side/control/factions/state:n,...#...;players;units;fps` |
| `ALIVE` | `comps` | what ALiVE built (field HQs, camps): `count=n;class@faction@x,y;...`, as many as fit one log line |

### Settings (kept across restarts)

| Action | Arguments | Result |
|---|---|---|
| `SET` | `<name> <value>` | `name=value`; checked against the setting's range; saved in the server profile |
| `RESET` | `<name>` or `all` | back to the code's value, and forgotten by the profile |

The settings (`TUNE` prints them with their ranges):

| Name | Default | What it does |
|---|---|---|
| `ns.on` | 1 | night scaling, crates and bonuses on (1) or off (0, every value stays at `.start`) |
| `ns.full` | 30 | night number at which every scaled value reaches its `.full` value |
| `ns.outbreak.start` / `.full` | 0.4 / 0.7 | chance of a zombie outbreak at nightfall and each night hour |
| `ns.pertown.start` / `.full` | 20 / 35 | zombies in an infested town a player comes near |
| `ns.cap.start` / `.full` | 60 / 90 | outbreak zombies in all (half under 20 frames/s) |
| `ns.heli.start` / `.full` | 0.33 / 0.75 | chance of a night helicopter on a night |
| `ns.helizombie.start` / `.full` | 0.25 / 0.5 | share of night helicopters that bring zombies |
| `ns.helizeds.start` / `.full` | 10 / 16 | zombies aboard a zombie helicopter (no more than its seats) |
| `ns.crates.start` / `.full` | 1 / 3 | supply crates a night (a fraction is a chance of one more) |
| `ns.overcast.start` / `.full` | 0 / 0.7 | least overcast at night (darker) |
| `ns.fog.start` / `.full` | 0 / 0.25 | least fog at night |
| `ns.missionmoney.start` / `.full` | 2000 / 6000 | faction money for a mission finished at night |
| `ns.missionsupport.start` / `.full` | 5 / 15 | rebel support in the nearest town for a mission finished at night |
| `ns.survivemoney.start` / `.full` | 1000 / 3000 | money for each player on from nightfall to dawn without dying |
| `ns.survivefaction.start` / `.full` | 2000 / 6000 | faction money when at least one player made it through a night |
| `boss.chance` | 0.05 | chance that SCP-096 comes on a night |
| `boss.health` | 25000 | SCP-096's health pool |
| `boss.speed` | 9 | SCP-096's speed in m/s when it hunts |
| `horror.chance` | 0.33 | chance that a town a player enters at night has Horror Mod bodies and props |

A value between night 1 and night `ns.full` is a straight line from `.start` to `.full`:
`value = start + (full - start) × (night − 1) / (ns.full − 1)`.

### Time, weather, night

| Action | Arguments | Result |
|---|---|---|
| `TIMESPEED` | `<0.1..120>` | game time runs that many times real time (x4 on live: ~4 h day, 2 h night) |
| `SETTIME` | `<hour> [minute]` | sets the game clock (night: `SETTIME 23`) |
| `WEATHER` | `<overcast 0-1> <rain 0-1> <fog 0-0.5>` | changes the weather now; holds the automatic cycle 30 min |
| `WEATHERCYCLE` | `0` / `1` | automatic weather phases off / on |
| `NIGHT` | `0` / `1` | the night horror (outbreaks, victims, alerts) off / on |
| `NIGHTNO` | `[n]` | reads this campaign's night number and level, or sets it |
| `OUTBREAK` | – | an outbreak at the next night check (if it is night and none is running) |
| `CRATE` | `[<player>]` | a night supply crate now, 400–900 m from that player (or a random one) |
| `ZHELI` | `0` / `1` / `good` / `zombie` | night helicopter off / on, or one now |
| `BOSS` | `0` / `1` / `now` | SCP-096 nights off / on, or now |
| `SCARE` | `<player>` | the radio answers that player with a fright |
| `TOWNLIFE` | `0` / `1` | civilians and cars in towns near players off / on |

### Supports and fire

| Action | Arguments |
|---|---|
| `AIRDROP` | `<AMMO|MEDICAL|LAUNCHER|SUPPORT> <player>` |
| `MORTAR` | `<player or ""> <rounds 1-6>` – on enemies near a player, never danger close |
| `FIREMISSION` | `<grid> <rounds 1-8>` |
| `AIRSTRIKE` | `<grid> <player or "">` – four bombs; refused within 200 m of a player |
| `ILLUM` | `<grid or ""> <player or "">` |
| `SMOKE` | `<grid or ""> <player or "">` |
| `MEDEVAC` | `<id> <player> [auto]` |
| `BACKUP` | `<id> <player>` – air-inserted squad with gunship escort |
| `UAV` | `<id> <player>` – 15 min loitering UCAV, spots as `A3GM|uavspot|...`; a waypoint the caller adds with the UAV terminal takes over from the loiter (`A3GM|uav|<id>|retasked|...`) |
| `TRANSPORT` | `<id> <player> <grid or HQ>` |
| `GUNSHIP` | `<id> <player>` – 10 min orbit |
| `QRF` | `<player or @grid> <size 2-8>` – enemy infantry hunting from 500–700 m |
| `CANCEL` | `<id>` |

### Map, chat, campaign

| Action | Arguments |
|---|---|
| `SAY` | `<text> [who speaks]` – side chat line (default OVERLORD) |
| `MARK` / `UNMARK` | `<id> <grid> <NATO type> <text> [reporter]` / `<id>` |
| `MISSION` | `<type> <player>` – start an Antistasi mission the way Petros does |
| `MEMBERS` | `<steam id> ...` – make them campaign members (queued until the campaign loads) |
| `UNLOCK` | `<class> ...` or `mags <weapon> [text]` – unlimited in the arsenal, kept with the campaign from its next save; `mags` = every magazine the weapon takes, or those whose ammo class contains text (`556`); `UNLOCK owned` = every item the arsenal holds a count of, topped up to the campaign's unlock threshold and then unlocked by Antistasi's own pass (its rules may keep some limited) |
| `MAFIA` | `<status|relocate|racket|reveal|hit|funds|playable> [arg]` – needs the Mafia extender |

## Log lines

| Line | When |
|---|---|
| `A3GM|listening` / `A3GM|ready` | the poll loop started / the campaign has loaded |
| `A3GM|done|<id>|<ACTION>|ok|fail|<detail>` | every command |
| `A3GM|tune|<name>|<value>|set|reset|loaded` | a setting changed, or a saved one applied at start |
| `A3GM|ns|start|night n|level l`, `A3GM|ns|night n|level l` | night scaling at start, at each nightfall |
| `A3GM|ns|crate|<grid>|tier t|n items`, `A3GM|ns|crate|gone|n` | a night crate, the crates removed at dawn |
| `A3GM|ns|mission|<task>|<type>|money m|support s` | a mission finished at night paid |
| `A3GM|ns|survived|n players|money m each|faction f` | the bonus at dawn |
| `A3GM|support|zheli|<id>|<stage>|<player>|<detail>` | night helicopter: launched, aboard, landed, zombies, gone |
| `A3GM|time|speed n`, `A3GM|time|set h:m` | clock changes |
| `A3GM|unlock|n|<classes>` | arsenal unlocks |
| `A3GM|modfix|nimitz|<functions>` | the functions of the Nimitz support mod that did not compile and were put right |
| `A3GM|roofsite|<site>|flag`, `A3GM|roofsite|<site>|arrived|<name>` | the flag, or someone who fast travelled, was lifted onto the roof |
| `A3GM|modfix|fp1|retasked|<grid>` | an FP-1 drone left its loiter for the waypoint behind it |
| `A3GM|weather|<phase>|...` | each weather phase |
| `A3GM|night|outbreak|n towns` | an outbreak |

## Repairs of other mods (`fn_modfix.sqf`)

| Mod | Fault | Repair |
|---|---|---|
| [A3UE] Nimitz Support 3840985912 | `getFlagTexture` is not a command: `applyFactionFlag` and `initDeckObjectsClient` do not compile, so the carrier's flag keeps the wrong texture and no player gets the deck menus | the mod's own files, with the word put right, on the server and every client; only while the functions are missing |
| FP-1 strike drones 3851868591 | the autopilot looks 300 m ahead and climbs 5 m/s at most: it flies into slopes | its altitude setting is raised in time to clear the ground ahead by 80 m, then put back; the operator's own setting is the floor. Its climb rate stays: kilometres of slope steeper than 1 in 10 still beat it |
| the same | a LOITER waypoint is never left | once reached, the drone goes on when there is a waypoint behind it |

The two compile errors of the Nimitz mod are still logged at each start: they come before the repair.

## Sites on a roof (`fn_roofsite.sqf`)

A marker has no height: Antistasi puts a site's flag, its men and everyone who fast travels there on the terrain.
In the Walled City that is a sewer 54 m under the hospital roof `outpost_32` stands on. The function lifts them to
the roof as they appear: the first men to fixed posts, which they hold (AI finds no path on a roof), the rest to open
ground beside it. A vehicle goes to the site's vehicle place. Whoever walks in below is left alone (only a jump of
more than 100 m counts as an arrival). Another server addon adds its own sites to `A3GM_roofsites`; the format is in
the file.

## Adding a command

1. Write the function in the module it belongs to (`functions/fn_<module>.sqf`). It takes the argument
   array and returns `[true, "detail"]` or `[false, "reason"]`. Accept numbers as text with `A3GM_fnc_num`.
2. Put it on the whitelist: in `fn_init.sqf`'s `A3GM_actions`, or from a module with
   `if (!isNil "A3GM_actions") then { A3GM_actions set ["NAME", A3GM_fnc_name] };`.
3. A value someone will want to change goes through the settings instead of a new command:
   `["module.name", "A3GM_module_var", min, max, "what it does"] call A3GM_fnc_tunable;` right after the
   variable gets its value. `TUNE`, `SET` and `RESET` then cover it.
4. Write or extend a test in `bridge/tests/` (one `step|[name, pass, text]` line per check, value PASS or FAIL),
   run it on the test server, and check `test/bed.py errors`.
5. Document the command here and add examples to `training/`.

## Tests

| Test | What it proves |
|---|---|
| `bridge/tests/zheli.sqf` | the night helicopter spawns, flies in, lands, and its zombies get out at the door |
| `bridge/tests/unlock.sqf` | after `UNLOCK mags CUP_arifle_M4A1`: every M4 magazine in the unlocked lists and unlimited in the arsenal |
| `bridge/tests/arsenal_owned.sqf` | `UNLOCK owned`: every counted arsenal item ends up unlimited, or in stock at the threshold when the campaign's rules keep it limited |
| `bridge/tests/uav.sqf` | the caller's terminal connects to the support UAV, which leaves its loiter for a waypoint added later |
| `bridge/tests/modfix.sqf` | the Nimitz functions, deck and flag; FP-1 drones clear high ground the old autopilot hits, and leave a loiter |
| `bridge/tests/roofsite.sqf` | every roof outpost: fast travel, flag and men end on the roof and stay alive; a man walking in the sewer is left there |
| `bridge/tests/alive.sqf` | generic build on an ALiVE mission: `ALIVE` and `ALIVE comps` answer with the campaign's numbers |
| `bridge/tests/textnumbers.sqf` | MORTAR, FIREMISSION, WEATHER and QRF read numbers sent as text and refuse words |
| `bridge/tests/nightscale.sqf` | night counting, every value at `.full`, darker nights, crates, the mission and survival bonuses, outbreak size |

```
test/bed.py up live --bridge a3gm.pbo && test/bed.py scenario campaign
test/bed.py run bridge/tests/nightscale.sqf 900
test/bed.py errors && test/bed.py down
```
