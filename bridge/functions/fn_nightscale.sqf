// A3GM night scaling (owner, 2026-12-18): nights get harder, and pay better, as the campaign goes on. Server only, postInit.
// Antistasi has no day counter, so the bridge counts nights: A3GM_ns_night goes up by one at each nightfall and is kept
// per campaign in the server profile. The level runs from 0 on night 1 to 1 on night ns.full and stays there; every
// scaled value goes in a straight line from its .start value (night 1) to its .full value (night ns.full).
//   harder:  zombie outbreaks (chance per night hour, zombies a town, zombies in all), the night helicopter (nights with
//            one, the zombie share, zombies aboard), overcast and fog floors at night (darker: night vision matters)
//   worth it: supply crates after dark (more, and better gear, later on), a bonus for a mission finished at night,
//            a bonus for each player who is on from nightfall to dawn without dying
// Off (SET ns.on 0): level 0 all the time, so every value stays at its .start value (the old behaviour, without the
// crates and bonuses). All numbers: TUNE ns. Change one: SET ns.<name> <value>.
//   A3GM|ns|night <n>|level <l>        at each nightfall
//   A3GM|ns|crate|<grid>|tier <t>|<items> items     A3GM|ns|crate|gone|<n>
//   A3GM|ns|mission|<task>|<type>|money <m>|support <s>
//   A3GM|ns|survived|<n> players|money <each> each|faction <f>
if (!isServer) exitWith {};

A3GM_ns_on = 1;
A3GM_ns_night = 0;        // this campaign's night number (SET ns.night to move it)
A3GM_ns_full = 30;        // the night number from which everything is at its .full value
A3GM_ns_level = 0;        // read only: 0 .. 1
A3GM_ns_dark = false;     // inside a counted night
A3GM_ns_crates = [];      // tonight's crates
A3GM_ns_died = [];        // UIDs of players killed since nightfall
A3GM_ns_key = "";         // profile key of this campaign's night number

// [key, value on night 1, value at full, min, max, text]: A3GM_ns_<key>_0 and _1, tunables ns.<key>.start / .full
A3GM_ns_curves = [
    ["outbreak",      0.4,  0.7,  0, 1,     "chance of a zombie outbreak at nightfall and at each night hour"],
    ["pertown",       20,   35,   0, 60,    "zombies in an infested town a player comes near"],
    ["cap",           60,   90,   0, 150,   "zombies from outbreaks in all (half that while the server runs under 20 frames/s)"],
    ["heli",          1/3,  0.75, 0, 1,     "chance of a night helicopter on a night"],
    ["helizombie",    0.25, 0.5,  0, 1,     "share of the night helicopters that bring zombies"],
    ["helizeds",      10,   16,   1, 24,    "zombies aboard a zombie helicopter (no more than its seats)"],
    ["crates",        1,    3,    0, 8,     "supply crates a night (a fraction is a chance of one more)"],
    ["overcast",      0,    0.7,  0, 1,     "least overcast at night (cloud hides the moon: darker)"],
    ["fog",           0,    0.25, 0, 0.5,   "least fog at night"],
    ["missionmoney",  2000, 6000, 0, 50000, "faction money for a mission finished at night"],
    ["missionsupport",5,    15,   0, 50,    "rebel support in the nearest town for a mission finished at night"],
    ["survivemoney",  1000, 3000, 0, 50000, "money for each player on from nightfall to dawn without dying"],
    ["survivefaction",2000, 6000, 0, 50000, "faction money when at least one player made it through a whole night"]
];
{
    _x params ["_key", "_v0", "_v1"];
    missionNamespace setVariable [format ["A3GM_ns_%1_0", _key], _v0];
    missionNamespace setVariable [format ["A3GM_ns_%1_1", _key], _v1];
} forEach A3GM_ns_curves;

// "key" -> its value tonight
A3GM_ns_fnc_val = {
    private _a = missionNamespace getVariable [format ["A3GM_ns_%1_0", _this], 0];
    private _b = missionNamespace getVariable [format ["A3GM_ns_%1_1", _this], _a];
    _a + (_b - _a) * A3GM_ns_level
};

A3GM_ns_fnc_relevel = {
    A3GM_ns_level = if (A3GM_ns_on > 0) then { ((A3GM_ns_night - 1) / ((A3GM_ns_full - 1) max 1)) max 0 min 1 } else { 0 };
};

// Called by every night module before it reads a value: counts a new night once, whichever module sees it first
A3GM_ns_fnc_sync = {
    private _dark = sunOrMoon < 0.5;
    if (_dark && {!A3GM_ns_dark}) then {
        A3GM_ns_dark = true;
        A3GM_ns_night = A3GM_ns_night + 1;
        if (A3GM_ns_key != "") then { profileNamespace setVariable [A3GM_ns_key, A3GM_ns_night]; saveProfileNamespace };
        call A3GM_ns_fnc_relevel;
        diag_log text format ["A3GM|ns|night %1|level %2", A3GM_ns_night, A3GM_ns_level toFixed 2];
    };
    if (!_dark && {A3GM_ns_dark}) then { A3GM_ns_dark = false };
};

// [overcast, fog] floors now: 0 by day
A3GM_ns_fnc_floors = {
    if (sunOrMoon >= 0.5) exitWith { [0, 0] };
    ["overcast" call A3GM_ns_fnc_val, "fog" call A3GM_ns_fnc_val]
};

// a player's UID, or a stand-in's name (tests)
A3GM_ns_fnc_id = { if (isPlayer _this) then { getPlayerUID _this } else { str _this } };

// Gear by tier; classes that are not loaded are left out. [class, how many]
A3GM_ns_gear = [
    // 1: what a guerrilla finds early on
    [["CUP_arifle_AKM", 2], ["CUP_30Rnd_762x39_AK47_M", 12], ["CUP_arifle_AK74", 1], ["CUP_30Rnd_545x39_AK_M", 8],
     ["FirstAidKit", 10], ["HandGrenade", 4], ["SmokeShell", 4], ["Chemlight_green", 6], ["CUP_HandGrenade_RGD5", 4]],
    // 2: better rifles, first night vision
    [["CUP_arifle_M4A1", 2], ["CUP_30Rnd_556x45_Stanag", 12], ["CUP_optic_CompM2_Black", 2], ["CUP_lmg_PKM", 1],
     ["CUP_100Rnd_TE4_LRT4_762x54_PK_Tracer_Green_M", 4], ["CUP_NVG_PVS7", 2], ["NVGoggles_INDEP", 1], ["Medikit", 1],
     ["FirstAidKit", 10], ["CUP_HandGrenade_M67", 4], ["I_IR_Grenade", 2]],
    // 3: what makes the dark yours
    [["CUP_arifle_M4A1_black", 2], ["CUP_30Rnd_556x45_Stanag", 16], ["CUP_muzzle_snds_M16", 2], ["CUP_optic_ACOG", 2],
     ["CUP_NVG_PVS14", 3], ["CUP_NVG_PVS15_black", 1], ["NVGoggles_OPFOR", 1], ["CUP_launch_RPG7V", 1], ["CUP_PG7V_M", 3],
     ["CUP_lmg_M240", 1], ["CUP_100Rnd_TE4_LRT4_Red_Tracer_762x51_Belt_M", 4], ["Medikit", 1], ["FirstAidKit", 12],
     ["Laserdesignator", 1], ["I_IR_Grenade", 4]]
];
A3GM_ns_crateClass = "Box_IND_Wps_F";

// [player or objNull for a random one] -> crate or objNull. A flat, dry place 400 to 900 m from the player.
A3GM_ns_fnc_crate = {
    params [["_who", objNull]];
    private _players = call A3GM_night_fnc_players;
    if (isNull _who && {_players isNotEqualTo []}) then { _who = selectRandom _players };
    if (isNull _who) exitWith { objNull };
    private _pos = [];
    for "_i" from 1 to 15 do {
        private _q = [_who getPos [400 + random 500, random 360], 0, 60, 3, 0, 0.2, 0] call BIS_fnc_findSafePos;
        if (count _q == 2 && {!surfaceIsWater _q} && {_players findIf { _x distance2D _q < 300 } < 0}) exitWith { _pos = _q };
    };
    if (_pos isEqualTo []) exitWith { diag_log text "A3GM|ns|crate|skipped|no place"; objNull };
    private _tier = 1 + floor (A3GM_ns_level * 2.999);
    private _box = createVehicle [A3GM_ns_crateClass, _pos, [], 0, "NONE"];
    clearWeaponCargoGlobal _box; clearMagazineCargoGlobal _box; clearItemCargoGlobal _box; clearBackpackCargoGlobal _box;
    private _n = 0;
    {
        _x params ["_c", "_k"];
        switch (true) do {
            case (isClass (configFile >> "CfgWeapons" >> _c) && {getNumber (configFile >> "CfgWeapons" >> _c >> "type") in [1, 2, 4]}): { _box addWeaponCargoGlobal [_c, _k]; _n = _n + _k };
            case (isClass (configFile >> "CfgWeapons" >> _c)): { _box addItemCargoGlobal [_c, _k]; _n = _n + _k };
            case (isClass (configFile >> "CfgMagazines" >> _c)): { _box addMagazineCargoGlobal [_c, _k]; _n = _n + _k };
        };
    } forEach (A3GM_ns_gear select (_tier - 1));
    private _light = createVehicle ["Chemlight_blue", _pos getPos [1.5, random 360], [], 0, "CAN_COLLIDE"];
    _box setVariable ["A3GM_light", _light];
    private _m = createMarker [format ["A3GM_crate_%1", round (time * 10)], _pos];
    _m setMarkerType "mil_box"; _m setMarkerColor "ColorBlue"; _m setMarkerText "Night cache";
    _box setVariable ["A3GM_marker", _m];
    A3GM_ns_crates pushBack _box;
    diag_log text format ["A3GM|ns|crate|%1|tier %2|%3 items", mapGridPosition _pos, _tier, _n];
    [format ["All stations, Overlord. A supply cache went down at grid %1, blue light. It will not be there at first light.", mapGridPosition _pos]] call A3GM_fnc_say;
    _box
};

A3GM_ns_fnc_cratesGone = {
    { if (!isNull _x) then { deleteVehicle (_x getVariable ["A3GM_light", objNull]); deleteMarker (_x getVariable ["A3GM_marker", ""]); deleteVehicle _x } } forEach A3GM_ns_crates;
    if (A3GM_ns_crates isNotEqualTo []) then { diag_log text format ["A3GM|ns|crate|gone|%1", count A3GM_ns_crates] };
    A3GM_ns_crates = [];
};

// Tunables (names ns.<key>.start / ns.<key>.full, plus these)
if (!isNil "A3GM_fnc_tunable") then {
    ["ns.on", "A3GM_ns_on", 0, 1, "night scaling, crates and bonuses on (1) or off (0)"] call A3GM_fnc_tunable;
    ["ns.full", "A3GM_ns_full", 2, 500, "night number at which every scaled value reaches its .full value"] call A3GM_fnc_tunable;
    {
        _x params ["_key", "", "", "_min", "_max", "_text"];
        [format ["ns.%1.start", _key], format ["A3GM_ns_%1_0", _key], _min, _max, _text + ", on night 1"] call A3GM_fnc_tunable;
        [format ["ns.%1.full", _key], format ["A3GM_ns_%1_1", _key], _min, _max, _text + ", from night ns.full"] call A3GM_fnc_tunable;
    } forEach A3GM_ns_curves;
};

// NIGHTNO [n]: this campaign's night number, read or set (kept in the profile)
A3GM_fnc_nightNo = {
    params [["_n", -1]];
    _n = _n call A3GM_fnc_num;
    if (isNil "_n" || {_n < 0}) exitWith { [true, format ["night %1, level %2", A3GM_ns_night, A3GM_ns_level toFixed 2]] };
    A3GM_ns_night = floor _n;
    if (A3GM_ns_key != "") then { profileNamespace setVariable [A3GM_ns_key, A3GM_ns_night]; saveProfileNamespace };
    call A3GM_ns_fnc_relevel;
    diag_log text format ["A3GM|ns|night %1|level %2|set", A3GM_ns_night, A3GM_ns_level toFixed 2];
    [true, format ["night %1, level %2", A3GM_ns_night, A3GM_ns_level toFixed 2]]
};

// CRATE [player name]: a night crate now (any time of day)
A3GM_fnc_crateNow = {
    params [["_name", "", [""]]];
    private _players = call A3GM_night_fnc_players;
    private _who = if (_name == "") then { objNull } else { _players param [_players findIf { name _x == _name }, objNull] };
    if (_name != "" && {isNull _who}) exitWith { [false, "no such player"] };
    if (_players isEqualTo []) exitWith { [false, "no player"] };
    private _box = [_who] call A3GM_ns_fnc_crate;
    if (isNull _box) exitWith { [false, "no place for a crate"] };
    [true, format ["crate at %1, tier %2", mapGridPosition _box, 1 + floor (A3GM_ns_level * 2.999)]]
};

[] spawn {
    waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
    // this campaign's night number
    A3GM_ns_key = format ["A3GM_nightNo_%1", if (isNil "A3A_saveTarget") then { "default" } else { A3A_saveTarget param [1, "default"] }];
    A3GM_ns_night = profileNamespace getVariable [A3GM_ns_key, A3GM_ns_night];
    A3GM_ns_dark = sunOrMoon < 0.5;   // a night the server starts in was counted before the restart (or is night 0 -> 1 below)
    if (A3GM_ns_night == 0 && {A3GM_ns_dark}) then { A3GM_ns_dark = false };
    call A3GM_ns_fnc_relevel;
    diag_log text format ["A3GM|ns|start|night %1|level %2", A3GM_ns_night, A3GM_ns_level toFixed 2];
    private _wasDark = false;
    private _crateTimes = [];
    private _done = [];          // task ids already paid or seen finished
    private _nightPlayers = [];  // UIDs on at nightfall
    addMissionEventHandler ["EntityKilled", {
        params ["_unit"];
        if (isPlayer _unit || {_unit in A3GM_night_standins}) then { A3GM_ns_died pushBack (_unit call A3GM_ns_fnc_id) };
    }];
    { _done pushBack (_x select 0) } forEach ((missionNamespace getVariable ["A3A_tasksData", []]) select { (_x select 2) == "SUCCEEDED" });
    while { true } do {
        sleep 10;
        call A3GM_ns_fnc_sync;
        private _on = A3GM_ns_on > 0;
        if (A3GM_ns_dark && {!_wasDark}) then {
            _wasDark = true;
            // tonight's crates, spread over the first two game hours
            private _k = "crates" call A3GM_ns_fnc_val;
            private _count = floor _k + ([0, 1] select (random 1 < (_k - floor _k)));
            _crateTimes = [];
            if (_on) then { for "_i" from 1 to _count do { _crateTimes pushBack (time + (random 7200) / (timeMultiplier max 0.1)) } };
            _nightPlayers = (call A3GM_night_fnc_players) apply { _x call A3GM_ns_fnc_id };
            A3GM_ns_died = [];
            // darker at once, not only at the weather cycle's next phase
            (call A3GM_ns_fnc_floors) params ["_oc", "_fg"];
            // the forecast, not the value now: a weather change already under way may be heading lower
            if (_on && {overcastForecast < _oc}) then { 120 setOvercast _oc };
            if (_on && {fogForecast < _fg}) then { 120 setFog _fg };
        };
        if (!A3GM_ns_dark && {_wasDark}) then {
            _wasDark = false;
            call A3GM_ns_fnc_cratesGone;
            // made it through the night: on at nightfall, on now, not dead in between
            private _made = (call A3GM_night_fnc_players) select { (_x call A3GM_ns_fnc_id) in _nightPlayers && {!((_x call A3GM_ns_fnc_id) in A3GM_ns_died)} };
            if (_on && {_made isNotEqualTo []}) then {
                private _each = round ("survivemoney" call A3GM_ns_fnc_val);
                private _faction = round ("survivefaction" call A3GM_ns_fnc_val);
                { if (isPlayer _x) then { [_each, true] remoteExec ["A3A_fnc_resourcesPlayer", _x] } } forEach _made;
                if (_faction > 0) then { [0, _faction] spawn A3A_fnc_resourcesFIA };
                diag_log text format ["A3GM|ns|survived|%1 players|money %2 each|faction %3", count _made, _each, _faction];
                [format ["All stations, Overlord. You held through the night. %1 each, and %2 to the cause.", _each, _faction]] call A3GM_fnc_say;
            };
            _nightPlayers = [];
        };
        // crates due
        if (_crateTimes isNotEqualTo [] && {A3GM_ns_dark}) then {
            private _due = _crateTimes select { time >= _x };
            _crateTimes = _crateTimes - _due;
            { [] call A3GM_ns_fnc_crate } forEach _due;
        };
        // missions finished at night
        {
            _x params ["_id", "_type", "_state"];
            if (_state == "SUCCEEDED" && {!(_id in _done)}) then {
                _done pushBack _id;
                if (_on && {sunOrMoon < 0.5}) then {
                    private _money = round ("missionmoney" call A3GM_ns_fnc_val);
                    private _support = round ("missionsupport" call A3GM_ns_fnc_val);
                    private _pos = [_id] call BIS_fnc_taskDestination;
                    if (_pos isEqualType objNull) then { _pos = getPos _pos };
                    if (_money > 0) then { [0, _money] spawn A3A_fnc_resourcesFIA };
                    if (_support > 0 && {_pos isEqualType []} && {count _pos >= 2} && {(_pos select 0) != 0}) then { [0, _support, _pos] spawn A3A_fnc_citySupportChange };
                    diag_log text format ["A3GM|ns|mission|%1|%2|money %3|support %4", _id, _type, _money, _support];
                    [format ["All stations, Overlord. Done in the dark: %1 to the cause, and the town will remember.", _money]] call A3GM_fnc_say;
                };
            };
        } forEach (missionNamespace getVariable ["A3A_tasksData", []]);
    };
};
