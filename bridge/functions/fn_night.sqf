// A3GM night: frightening nights (owner's brief, 2026-12-14). Server only, own postInit; works without the
// a3gm extension. Adds to A3GM_fnc_nightHorror (gore props in towns), which stays as it is.
// Uses Ultimate Horror Experience (UHE_Main) and Zombies and Demons (Ryanzombies) when they are loaded;
// each part is skipped without its mod.
//   A3GM|night|1 / A3GM|night|0        state for the Game Master, at each change and every 5 minutes
//   A3GM|night|event|kind|player       one effect on one player
//   A3GM|night|outbreak|n towns        zombie outbreak until dawn
if (!isServer) exitWith {};

A3GM_night_on = true;               // action NIGHT [0|1]
A3GM_night_standins = [];           // test hook: units treated as players
A3GM_night_forceOutbreak = false;   // test hook: outbreak at the next tick
A3GM_night_count = 0;
A3GM_night_uhe = isClass (configFile >> "CfgPatches" >> "UHE_Main");

A3GM_night_fnc_players = {
    ((allPlayers - entities "HeadlessClient_F") + A3GM_night_standins) select { alive _x }
};

// every sound file of the two mods, for noises in the dark
A3GM_night_noises = [];
{
    private _s = getArray (_x >> "sound");
    if (_s isNotEqualTo [] && {(_s select 0) isEqualType ""}) then {
        private _f = toLower (_s select 0);
        if ("ryanzombies\sounds" in _f || {"uhe\sounds" in _f}) then { A3GM_night_noises pushBackUnique ((_s select 0) trim ["\", 1]) };
    };
} forEach ("true" configClasses (configFile >> "CfgSounds"));

// Zombies on the invaders' side: hostile to the rebels and the occupants. No demons (they throw vehicles).
A3GM_night_zclasses = ("getNumber (_x >> 'scope') == 2 && {getText (_x >> 'faction') == 'Ryanzombiesfactionopfor'}"
    configClasses (configFile >> "CfgVehicles")) apply { configName _x } select {
    private _n = toLower _x; !("player" in _n) && {!("boss" in _n)}
};

A3GM_night_fnc_towns = {
    if (!isNil "citiesX") exitWith { citiesX apply { getMarkerPos _x } };
    (nearestLocations [[worldSize / 2, worldSize / 2], ["NameVillage", "NameCity", "NameCityCapital"], worldSize]) apply { locationPosition _x }
};

// [units, big red text, HQ chat line]
A3GM_night_fnc_tell = {
    params ["_to", "_title", "_line"];
    {
        [format ["<t size='1.6' color='#b00000'>%1</t>", _title], "PLAIN", 2, true, true] remoteExec ["titleText", _x];
        if (A3GM_night_uhe) then { [format ["UHE_Horror_Sound_%1_Sound_Unit", 1 + floor random 13]] remoteExec ["playSound", _x] };
        [[side group _x, "HQ"], format ["OVERLORD: %1", _line]] remoteExecCall ["sideChat", _x];
    } forEach (_to select { isPlayer _x });
};

// [player, kind or ""]: one effect on one player; returns the kind done
A3GM_night_fnc_victim = {
    params ["_p", ["_kind", ""]];
    private _kinds = ["noise"];
    if (A3GM_night_uhe && {isPlayer _p}) then {
        _kinds append ["sound", "area", "anxiety"];
        if (_p getVariable ["A3GM_night_blink", -1] != A3GM_night_count) then { _kinds pushBack "blink" };
        // teleport only on foot, awake, and not while being shot at
        if (isNull objectParent _p && {lifeState _p != "INCAPACITATED"} && {time - (_p getVariable ["A3GM_night_hit", -100]) > 30}) then {
            _kinds pushBack "teleport";
        };
    };
    if !(_kind in _kinds) then { _kind = selectRandom _kinds };
    if (_kind == "teleport") then {
        private _spots = (selectBestPlaces [getPosATL _p, 150, "forest + trees", 15, 8]) apply { _x select 0 }
            select { _x distance2D _p > 60 && {!surfaceIsWater _x} };
        if (_spots isEqualTo []) exitWith { _kind = "anxiety" };
        private _spot = selectRandom _spots;
        private _free = _spot findEmptyPosition [0, 15, "C_man_1"];
        if (_free isEqualTo []) then { _free = [_spot select 0, _spot select 1, 0] };
        // UHE's module moves whoever stands within 5 m of the logic to the object UHE_Tp_Blink, and back after 11 s
        private _there = createVehicle ["Land_HelipadEmpty_F", _free, [], 0, "CAN_COLLIDE"];
        private _logic = createVehicle ["Land_HelipadEmpty_F", getPosATL _p, [], 0, "CAN_COLLIDE"];
        missionNamespace setVariable ["UHE_Tp_Blink", _there, owner _p];
        [_p, _logic, _there] spawn {
            params ["_p", "_logic", "_there"];
            sleep 1;  // the two objects have to exist on the player's machine first
            _logic setPosATL getPosATL _p;
            [_logic, [], true] remoteExec ["UHE_fnc_moduleTeleportBlink", _p];
            sleep 40;
            { deleteVehicle _x } forEach [_logic, _there];
        };
    };
    switch (_kind) do {
        case "sound": { [_p] call UHE_fnc_playHorrorSound };
        case "area": { [getPosATL _p, "whisper", 150, 1, 5, false, false, true] call UHE_fnc_playAreaSound };
        case "anxiety": { [_p, 50 + random 30, 20 + random 20, random 1 < 0.3] remoteExec ["UHE_fnc_applyAnxiety", _p] };
        case "blink": {
            _p setVariable ["A3GM_night_blink", A3GM_night_count];
            // own blinks for 15 minutes, not UHE_fnc_applyBlinkGlobal: that one hands a text string to
            // BIS_fnc_textTiles, which reads a string as a picture path and stops the player's game with
            // a "Picture ... not found" box (owner, 2026-12-15)
            [[], {
                private _end = diag_tickTime + 900;
                while { diag_tickTime < _end } do {
                    sleep (30 + random 30);
                    private _t = [0.05, 0.08] select (random 1 < 0.3);
                    titleCut ["", "BLACK OUT", _t, false]; sleep (2 * _t); titleCut ["", "BLACK IN", _t, false];
                };
            }] remoteExec ["spawn", _p];
        };
        case "noise": {
            if (A3GM_night_noises isNotEqualTo []) then {
                private _pos = _p getPos [20 + random 40, (getDir _p) + 120 + random 120];  // behind the player
                playSound3D [selectRandom A3GM_night_noises, objNull, false, (AGLToASL _pos) vectorAdd [0, 0, 1.5], 3, 0.8 + random 0.3, 150];
            };
        };
    };
    diag_log text format ["A3GM|night|event|%1|%2", _kind, name _p];
    _kind
};

// [town centre, how many, players] -> units, in groups of five, none within 80 m of a player
A3GM_night_fnc_spawnZeds = {
    params ["_c", "_n", "_players"];
    private _side = if (isNil "Invaders") then { east } else { Invaders };
    private _units = [];
    private _grp = grpNull;
    for "_i" from 1 to _n do {
        if (_i % 5 == 1) then { _grp = createGroup [_side, true] };
        private _pos = [];
        for "_try" from 1 to 8 do {
            private _q = _c getPos [20 + random 110, random 360];
            if (!surfaceIsWater _q && {_players findIf { _x distance2D _q < 80 } < 0}) exitWith { _pos = _q };
        };
        if (_pos isNotEqualTo []) then { _units pushBack (_grp createUnit [selectRandom A3GM_night_zclasses, _pos, [], 5, "NONE"]) };
    };
    _units
};

// Game Master actions. SCARE [player name]: the radio answers with a fright. NIGHT [0|1]: all of this off / on.
A3GM_fnc_scare = {
    params [["_name", "", [""]]];
    private _players = call A3GM_night_fnc_players;
    private _i = _players findIf { name _x == _name };
    if (_i < 0) exitWith { [false, "no such player"] };
    [_players select _i, "sound"] call A3GM_night_fnc_victim;
    [_players select _i, "anxiety"] call A3GM_night_fnc_victim;
    [true, "scared"]
};
A3GM_fnc_nightSwitch = {
    params [["_on", 1, [0, ""]]];
    _on = _on call A3GM_fnc_num;
    if (isNil "_on") exitWith { [false, "0 or 1"] };
    A3GM_night_on = _on > 0;
    [true, ["off", "on"] select A3GM_night_on]
};
if (!isNil "A3GM_actions") then {
    A3GM_actions set ["SCARE", A3GM_fnc_scare];
    A3GM_actions set ["NIGHT", A3GM_fnc_nightSwitch];
};

[] spawn {
    private _night = false;
    private _hour = -1;
    private _lastLog = -1000;
    private _next = createHashMap;   // player -> time of the next effect
    private _told = [];              // players alerted this night
    private _towns = [];             // infested town centres
    private _zeds = createHashMap;   // index in _towns -> units
    while { true } do {
        sleep 15;
        private _players = call A3GM_night_fnc_players;
        private _isNight = A3GM_night_on && {sunOrMoon < 0.5};
        if (_isNight isNotEqualTo _night) then {
            _night = _isNight;
            _lastLog = -1000;
            if (_night) then {
                A3GM_night_count = A3GM_night_count + 1;
                _hour = -1;  // the first outbreak roll is at nightfall
                _told = [];
                _next = createHashMap;
            } else {
                { { deleteVehicle _x } forEach _y } forEach _zeds;
                _zeds = createHashMap;
                _towns = [];
                [_players, "DAWN", "All stations, Overlord. First light. You made it."] call A3GM_night_fnc_tell;
            };
        };
        if (time - _lastLog > 300) then {
            diag_log text format ["A3GM|night|%1", [0, 1] select _night];
            _lastLog = time;
        };
        if (_night) then {
            call A3GM_ns_fnc_sync;
            // the alert, also for whoever joins during the night
            private _new = _players select { isPlayer _x && {!(getPlayerUID _x in _told)} };
            if (_new isNotEqualTo []) then {
                [_new, "NIGHT HAS FALLEN", "All stations, Overlord. It is dark. Stay together. Do not trust the radio."] call A3GM_night_fnc_tell;
                _told append (_new apply { getPlayerUID _x });
            };
            // victims: one effect per player every 10 to 20 minutes
            {
                private _id = if (isPlayer _x) then { getPlayerUID _x } else { str _x };
                if (damage _x != _x getVariable ["A3GM_night_dmg", 0]) then {
                    _x setVariable ["A3GM_night_dmg", damage _x];
                    _x setVariable ["A3GM_night_hit", time];
                };
                private _at = _next getOrDefault [_id, -1];
                if (_at < 0 || {time >= _at}) then {
                    if (_at >= 0) then { [_x] call A3GM_night_fnc_victim };
                    _next set [_id, time + 600 + random 600];
                };
            } forEach _players;
            // outbreak: ns.outbreak (40 % on night 1; 15 % was too rare: owner, 2026-12-15) at nightfall and at each
            // new hour of the night, then half the towns until dawn
            if (floor dayTime != _hour || {A3GM_night_forceOutbreak}) then {
                _hour = floor dayTime;
                private _roll = A3GM_night_forceOutbreak || {random 1 < ("outbreak" call A3GM_ns_fnc_val)};
                A3GM_night_forceOutbreak = false;
                if (_roll && {_towns isEqualTo []} && {A3GM_night_zclasses isNotEqualTo []}) then {
                    private _all = call A3GM_night_fnc_towns;
                    _towns = (_all call BIS_fnc_arrayShuffle) select [0, ceil (count _all / 2)];
                    diag_log text format ["A3GM|night|outbreak|%1 towns", count _towns];
                    [_players, "THE DEAD ARE WALKING", "All stations, Overlord. Reports of... something in the towns. Avoid the towns until dawn."] call A3GM_night_fnc_tell;
                };
            };
            // zombies only where players are: ns.pertown a town, ns.cap in all (half that when the server is slow)
            private _cap = round (("cap" call A3GM_ns_fnc_val) / ([1, 2] select (diag_fps < 20)));
            private _perTown = round ("pertown" call A3GM_ns_fnc_val);
            private _alive = 0;
            { _alive = _alive + ({ alive _x } count _y) } forEach _zeds;
            {
                private _c = _x;
                private _here = _zeds getOrDefault [_forEachIndex, []];
                if (_here isEqualTo []) then {
                    if (_alive < _cap && {_players findIf { _x distance2D _c < 500 } >= 0}) then {
                        private _made = [_c, _perTown min (_cap - _alive), _players] call A3GM_night_fnc_spawnZeds;
                        _zeds set [_forEachIndex, _made];
                        _alive = _alive + count _made;
                    };
                } else {
                    if (_players findIf { _x distance2D _c < 800 } < 0) then {
                        { deleteVehicle _x } forEach _here;
                        _zeds deleteAt _forEachIndex;
                    } else {
                        // the mod's zombies only hunt what they know about, and they see little in the dark
                        private _prey = _players select { _x distance2D _c < 300 };
                        private _groups = (_here select { alive _x }) apply { group _x };
                        { private _g = _x; { _g reveal [_x, 1.5] } forEach _prey } forEach (_groups arrayIntersect _groups);
                    };
                };
            } forEach _towns;
        };
    };
};
