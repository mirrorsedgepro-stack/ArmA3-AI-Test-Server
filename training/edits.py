"""Hand-written file edits for the training set: requests the bridge's commands cannot do, and the change to
bridge/functions that does them. generate.py turns each into a diff against the current file, so a change
whose `old` text is no longer in the file fails the build of the set (python3 training/generate.py --selftest).

Each edit: id, file, requests (wordings; the last of three or more is held back for scoring), change [(old, new)],
note, and optionally cmds (bridge commands to send as well) and test (the scripted test that covers it).
"""

EDITS = [
    {
        "id": "crate-nvg-tier1",
        "file": "fn_nightscale.sqf",
        "requests": ["give the early night crates one pair of night vision goggles",
                     "first-tier caches should have an NVG in them",
                     "put night vision in the tier 1 night crate"],
        "change": [('["FirstAidKit", 10], ["HandGrenade", 4], ["SmokeShell", 4], ["Chemlight_green", 6], ["CUP_HandGrenade_RGD5", 4]],',
                    '["FirstAidKit", 10], ["HandGrenade", 4], ["SmokeShell", 4], ["Chemlight_green", 6], ["CUP_HandGrenade_RGD5", 4],\n'
                    '     ["CUP_NVG_PVS7", 1]],')],
        "note": "tier 1 (early nights) gets one PVS-7; classes that are not loaded are skipped",
        "test": "bridge/tests/nightscale.sqf",
    },
    {
        "id": "crate-closer",
        "file": "fn_nightscale.sqf",
        "requests": ["night crates land too far away, bring them within 500 m",
                     "put the supply caches 200 to 500 metres from the player",
                     "crates are too far, make them closer"],
        "change": [("// [player or objNull for a random one] -> crate or objNull. A flat, dry place 400 to 900 m from the player.",
                    "// [player or objNull for a random one] -> crate or objNull. A flat, dry place 200 to 500 m from the player."),
                   ("_who getPos [400 + random 500, random 360]", "_who getPos [200 + random 300, random 360]"),
                   ("{_players findIf { _x distance2D _q < 300 } < 0}", "{_players findIf { _x distance2D _q < 150 } < 0}")],
        "note": "200 to 500 m (was 400 to 900), and no closer than 150 m to any player (was 300); "
                "the crate step of bridge/tests/nightscale.sqf checks 390-960 m: change it to 190-560",
        "test": "bridge/tests/nightscale.sqf",
    },
    {
        "id": "crate-box",
        "file": "fn_nightscale.sqf",
        "requests": ["use the big supply crate model for night caches", "night caches should be the large supply box"],
        "change": [('A3GM_ns_crateClass = "Box_IND_Wps_F";', 'A3GM_ns_crateClass = "I_supplyCrate_F";')],
        "note": "the large supply crate (more room, easier to see); the contents are the same",
    },
    {
        "id": "crate-message",
        "file": "fn_nightscale.sqf",
        "requests": ["change what Overlord says when a crate drops: mention it is guarded",
                     "the crate radio call should warn it might be guarded"],
        "change": [('"All stations, Overlord. A supply cache went down at grid %1, blue light. It will not be there at first light."',
                    '"All stations, Overlord. A supply cache went down at grid %1, blue light. Expect company. It will not be there at first light."')],
        "note": "only the radio line changes (nothing guards it: say if you want enemies placed there too)",
    },
    {
        "id": "outbreak-third",
        "file": "fn_night.sqf",
        "requests": ["only a third of the towns should get zombies in an outbreak",
                     "outbreaks hit too many towns, make it a third",
                     "fewer infested towns per outbreak"],
        "change": [("_towns = (_all call BIS_fnc_arrayShuffle) select [0, ceil (count _all / 2)];",
                    "_towns = (_all call BIS_fnc_arrayShuffle) select [0, ceil (count _all / 3)];"),
                   ("// new hour of the night, then half the towns until dawn", "// new hour of the night, then a third of the towns until dawn")],
        "note": "a third of the towns (was half); the size of each town's wave is still ns.pertown (SET it for that)",
    },
    {
        "id": "scare-tunable",
        "file": "fn_night.sqf",
        "requests": ["make the time between night scares something I can tune",
                     "I want to change how often players get scared at night from the bridge",
                     "night scare interval as a setting"],
        "change": [("A3GM_night_standins = [];           // test hook: units treated as players",
                    "A3GM_night_standins = [];           // test hook: units treated as players\n"
                    "A3GM_night_scareEvery = 600;        // least seconds between two scares of one player (up to twice that)\n"
                    '["night.scareevery", "A3GM_night_scareEvery", 60, 3600, "least seconds between two night scares of a player (up to twice that)"] call A3GM_fnc_tunable;'),
                   ("_next set [_id, time + 600 + random 600];", "_next set [_id, time + A3GM_night_scareEvery * (1 + random 1)];")],
        "cmds": [],
        "note": "new setting night.scareevery (600 s, 60 to 3600); once built and installed: a3gm SET night.scareevery 300. "
                "Add it to docs/BRIDGE.md and training/system.txt",
    },
    {
        "id": "scare-often",
        "file": "fn_night.sqf",
        "requests": ["night scares every 5 to 10 minutes instead of 10 to 20", "scare the players twice as often at night"],
        "change": [("// victims: one effect per player every 10 to 20 minutes", "// victims: one effect per player every 5 to 10 minutes"),
                   ("_next set [_id, time + 600 + random 600];", "_next set [_id, time + 300 + random 300];")],
        "note": "5 to 10 real minutes per player (was 10 to 20)",
    },
    {
        "id": "zheli-sooner",
        "file": "fn_zheli.sqf",
        "requests": ["the night helicopter should come earlier in the night",
                     "make the zombie heli arrive in the first couple of hours of darkness",
                     "heli comes too late at night"],
        "change": [("A3GM_zheli_window = [2400, 21600];", "A3GM_zheli_window = [1200, 6000];")],
        "note": "20 to 120 game minutes after nightfall (was 40 to 400); at x4 that is 5 to 30 real minutes",
        "test": "bridge/tests/zheli.sqf",
    },
    {
        "id": "cap-fps",
        "file": "fn_night.sqf",
        "requests": ["halve the zombie cap when the server drops under 25 fps, not 20",
                     "protect the frame rate sooner: cut zombies below 25 fps"],
        "change": [('private _cap = round (("cap" call A3GM_ns_fnc_val) / ([1, 2] select (diag_fps < 20)));',
                    'private _cap = round (("cap" call A3GM_ns_fnc_val) / ([1, 2] select (diag_fps < 25)));'),
                   ("ns.cap in all (half that when the server is slow)", "ns.cap in all (half that under 25 frames/s)")],
        "note": "the cap halves under 25 server fps (was 20)",
    },
    {
        "id": "heal-command",
        "file": "fn_init.sqf",
        "requests": ["add a bridge command to fully heal a player",
                     "I want to be able to heal someone through the bridge",
                     "new command HEAL for a player"],
        "change": [('    ["MAFIA", A3GM_fnc_mafia],', '    ["MAFIA", A3GM_fnc_mafia],\n    ["HEAL", A3GM_fnc_heal],'),
                   ("A3GM_actions = createHashMapFromArray [",
                    "// HEAL <player>: full heal (ACE's own when loaded, where the player's unit is local)\n"
                    "A3GM_fnc_heal = {\n"
                    '    params [["_name", "", [""]]];\n'
                    "    private _u = [_name] call A3GM_fnc_supportTarget;\n"
                    '    if (isNull _u) exitWith { [false, "no such player"] };\n'
                    '    if (!isNil "ace_medical_treatment_fnc_fullHealLocal") then { [_u] remoteExec ["ace_medical_treatment_fnc_fullHealLocal", _u] } else { _u setDamage 0 };\n'
                    '    [true, format ["%1 healed", name _u]]\n'
                    "};\n\n"
                    "A3GM_actions = createHashMapFromArray [")],
        "note": "new action HEAL <player>; once installed: a3gm HEAL <name>. Add it to docs/BRIDGE.md and training/system.txt",
    },
    {
        "id": "survive-text",
        "file": "fn_nightscale.sqf",
        "requests": ["change the dawn message for surviving the night", "Overlord should say something better at dawn when we survive"],
        "change": [('"All stations, Overlord. You held through the night. %1 each, and %2 to the cause."',
                    '"All stations, Overlord. Sun is up and you are still standing. %1 each, and %2 to the cause."')],
        "note": "only the radio line at dawn changes",
    },
]
