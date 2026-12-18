// A3GM tune: named settings the Game Master can read and change while the server runs (preInit, server only).
// Each module registers its settings with A3GM_fnc_tunable; the actions are in fn_init.sqf's list:
//   TUNE [name or prefix]     ok|name=value (default d, min..max): text;...   every setting, or those starting with it
//   SET name value            ok|name=value     checked against the range, kept in the server profile (survives restarts)
//   RESET name|all            ok|name=default   back to the code's value, and forgotten by the profile
//   STATE                     ok|key=value;...  what the server is doing: time, night, events, players, fps
//   A3GM|tune|<name>|<value>|<set or reset or loaded>
// A number may also come as text ("0.5"): OVERLORD's typed-in commands send every argument as text.
if (!isServer) exitWith {};

A3GM_tunables = createHashMap;   // name -> [variable, default, min, max, text]
A3GM_tune_saved = profileNamespace getVariable ["A3GM_tune", createHashMap];
if !(A3GM_tune_saved isEqualType createHashMap) then { A3GM_tune_saved = createHashMap };

// "0.5" -> 0.5, 2 -> 2, "x" -> nil
A3GM_fnc_num = {
    if (_this isEqualType 0) exitWith { _this };
    if (_this isEqualType true) exitWith { [0, 1] select _this };
    if (_this isEqualType "" && {_this regexMatch "^ *-?[0-9]*\.?[0-9]+ *$"}) exitWith { parseNumber _this };
    nil
};

// [name, variable, min, max, text]: the variable's value at this moment is its default; a value saved by SET
// replaces it straight away. Call after the module has given the variable its value.
A3GM_fnc_tunable = {
    params ["_name", "_var", "_min", "_max", "_text"];
    private _default = missionNamespace getVariable _var;
    A3GM_tunables set [toLower _name, [_var, _default, _min, _max, _text]];
    private _saved = A3GM_tune_saved getOrDefault [toLower _name, nil];
    if (!isNil "_saved" && {_saved isEqualType 0} && {_saved >= _min} && {_saved <= _max}) then {
        missionNamespace setVariable [_var, _saved];
        diag_log text format ["A3GM|tune|%1|%2|loaded", toLower _name, _saved];
    };
};

A3GM_fnc_tuneText = {
    params ["_name"];
    (A3GM_tunables get _name) params ["_var", "_default", "_min", "_max", "_text"];
    format ["%1=%2 (default %3, %4..%5): %6", _name, missionNamespace getVariable _var, _default, _min, _max, _text]
};

A3GM_fnc_tune = {
    params [["_prefix", "", [""]]];
    _prefix = toLower _prefix;
    private _names = (keys A3GM_tunables) select { (_x select [0, count _prefix]) == _prefix };
    _names sort true;
    if (_names isEqualTo []) exitWith { [false, format ["no setting starts with '%1'", _prefix]] };
    private _full = (_names apply { [_x] call A3GM_fnc_tuneText }) joinString ";";
    if (count _full <= 900) exitWith { [true, _full] };
    // too long for one log line (about 1000 characters): values only, a curve's two ends as start>full
    private _val = { missionNamespace getVariable ((A3GM_tunables get _this) select 0) };
    private _short = (_names select { (_x select [count _x - 5]) != ".full" || {!(((_x select [0, count _x - 5]) + ".start") in A3GM_tunables)} }) apply {
        if ((_x select [count _x - 6]) == ".start") then {
            private _b = _x select [0, count _x - 6];
            format ["%1=%2>%3", _b, _x call _val, (_b + ".full") call _val]
        } else { format ["%1=%2", _x, _x call _val] }
    };
    private _out = (_short joinString ";") select [0, 860];
    [true, _out + " | TUNE <prefix> for ranges"]
};

A3GM_fnc_set = {
    params [["_name", "", [""]], ["_value", nil]];
    _name = toLower _name;
    if !(_name in A3GM_tunables) exitWith { [false, format ["unknown setting '%1' (TUNE lists them)", _name]] };
    (A3GM_tunables get _name) params ["_var", "_default", "_min", "_max"];
    private _n = if (isNil "_value") then { nil } else { _value call A3GM_fnc_num };
    if (isNil "_n") exitWith { [false, format ["%1 takes a number from %2 to %3", _name, _min, _max]] };
    if (_n < _min || {_n > _max}) exitWith { [false, format ["%1 takes %2 to %3", _name, _min, _max]] };
    missionNamespace setVariable [_var, _n];
    A3GM_tune_saved set [_name, _n];
    profileNamespace setVariable ["A3GM_tune", A3GM_tune_saved];
    saveProfileNamespace;
    diag_log text format ["A3GM|tune|%1|%2|set", _name, _n];
    [true, format ["%1=%2", _name, _n]]
};

A3GM_fnc_reset = {
    params [["_name", "", [""]]];
    _name = toLower _name;
    private _names = if (_name == "all") then { keys A3GM_tunables } else { [_name] select { _x in A3GM_tunables } };
    if (_names isEqualTo []) exitWith { [false, format ["unknown setting '%1'", _name]] };
    {
        (A3GM_tunables get _x) params ["_var", "_default"];
        missionNamespace setVariable [_var, _default];
        A3GM_tune_saved deleteAt _x;
        diag_log text format ["A3GM|tune|%1|%2|reset", _x, _default];
    } forEach _names;
    profileNamespace setVariable ["A3GM_tune", A3GM_tune_saved];
    saveProfileNamespace;
    [true, (_names apply { format ["%1=%2", _x, (A3GM_tunables get _x) select 1] }) joinString ";"]
};

// What the server is doing, for the Game Master and for tests
A3GM_fnc_state = {
    private _humans = (allPlayers - entities "HeadlessClient_F");
    private _get = { missionNamespace getVariable [_this select 0, _this select 1] };
    private _parts = [
        ["date", format ["%1-%2-%3 %4:%5%6", date select 0, date select 1, date select 2, date select 3, ["", "0"] select ((date select 4) < 10), date select 4]],
        ["night", [0, 1] select (sunOrMoon < 0.5)],
        ["sunOrMoon", sunOrMoon toFixed 2],
        ["timeSpeed", timeMultiplier],
        ["nightNo", ["A3GM_ns_night", 0] call _get],
        ["nightLevel", (["A3GM_ns_level", 0] call _get) toFixed 2],
        ["overcast", overcast toFixed 2],
        ["fog", fog toFixed 2],
        ["rain", rain toFixed 2],
        ["players", count _humans],
        ["standins", count (["A3GM_night_standins", []] call _get)],
        ["fps", round diag_fps],
        ["units", count allUnits],
        ["zombies", { alive _x && {typeOf _x in (["A3GM_night_zclasses", []] call _get)} } count allUnits],
        ["crates", count ((["A3GM_ns_crates", []] call _get) select { !isNull _x })],
        ["zheliBusy", [0, 1] select (["A3GM_zheli_busy", false] call _get)],
        ["bossBusy", [0, 1] select (["A3GM_boss_busy", false] call _get)],
        ["campaign", [0, 1] select (["serverInitDone", false] call _get)],
        ["money", if (isNil "server") then { -1 } else { server getVariable ["resourcesFIA", -1] }],
        ["hr", if (isNil "server") then { -1 } else { server getVariable ["hr", -1] }]
    ];
    [true, (_parts apply { format ["%1=%2", _x select 0, _x select 1] }) joinString ";"]
};

// SETTIME hour [minute]: the game's clock (tests and the Game Master: "make it night")
A3GM_fnc_setTime = {
    params [["_h", -1], ["_m", 0]];
    _h = _h call A3GM_fnc_num; _m = _m call A3GM_fnc_num;
    if (isNil "_h" || {isNil "_m"} || {_h < 0} || {_h > 23} || {_m < 0} || {_m > 59}) exitWith { [false, "hour 0 to 23, minute 0 to 59"] };
    setDate [date select 0, date select 1, date select 2, floor _h, floor _m];
    diag_log text format ["A3GM|time|set %1:%2", floor _h, floor _m];
    [true, format ["%1:%2%3", floor _h, ["", "0"] select (_m < 10), floor _m]]
};
