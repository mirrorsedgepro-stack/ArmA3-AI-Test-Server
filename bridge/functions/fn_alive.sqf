// A3GM ALIVE: what an ALiVE campaign looks like right now. Registered only when ALiVE is loaded (docs/BRIDGE.md,
// "Other game modes").
//   ALIVE          virtual groups per side, men, groups spawned, each commander's objectives by state, frame rate
//   ALIVE comps    what ALiVE built (field HQs, camps): class, faction, position; as many as fit one log line
if (!isServer || {!isClass (configFile >> "CfgPatches" >> "alive_main")}) exitWith {};
// (the action is A3GM_fnc_aliveState: A3GM_fnc_alive is this file, compiled final by CfgFunctions)

A3GM_fnc_aliveState = {
    params [["_what", "", [""]]];
    if (isNil "ALIVE_profileHandler") exitWith { [false, "ALiVE has not started its profile system yet"] };
    if (toLower _what == "comps") exitWith {
        private _store = missionNamespace getVariable ["ALiVE_PCOMPOSITIONS", [] call ALIVE_fnc_hashCreate];
        ([_store, "compositions", [[], []]] call ALIVE_fnc_hashGet) params ["_at", "_data"];
        private _rows = [];
        {
            (_data select _forEachIndex) params ["_path", "", ["_faction", ""]];
            _rows pushBack format ["%1@%2@%3,%4", _path select (count _path - 1), _faction, round (_x select 0), round (_x select 1)];
        } forEach _at;
        private _out = format ["count=%1", count _rows];
        { if (count _out + count _x < 900) then { _out = _out + ";" + _x } } forEach _rows;      // a log line holds about 1000 characters
        [true, _out]
    };
    private _sides = ["WEST", "EAST", "GUER", "CIV"] apply { format ["%1:%2", _x, count ([ALIVE_profileHandler, "getProfilesBySide", _x] call ALIVE_fnc_profileHandler)] };
    private _opcoms = (missionNamespace getVariable ["OPCOM_instances", []]) apply {
        private _states = createHashMap;
        { private _s = [_x, "opcom_state", "none"] call ALIVE_fnc_hashGet; _states set [_s, (_states getOrDefault [_s, 0]) + 1] } forEach ([_x, "objectives", []] call ALIVE_fnc_hashGet);
        format ["%1/%2/%3/%4", [_x, "side", ""] call ALIVE_fnc_hashGet, [_x, "controltype", ""] call ALIVE_fnc_hashGet,
            ([_x, "factions", []] call ALIVE_fnc_hashGet) joinString "+", ((keys _states) apply { format ["%1:%2", _x, _states get _x] }) joinString ","]
    };
    [true, format ["date=%1;profiles=%2;men=%3;spawned=%4;opcom=%5;players=%6;units=%7;fps=%8",
        date joinString "-", _sides joinString ",", [ALIVE_profileHandler, "getUnitCount"] call ALIVE_fnc_profileHandler,
        count ([ALIVE_profileHandler, "getActiveEntities"] call ALIVE_fnc_profileHandler), _opcoms joinString "#",
        count (allPlayers - entities "HeadlessClient_F"), count allUnits, round diag_fps]]
};
A3GM_actions set ["ALIVE", A3GM_fnc_aliveState];
