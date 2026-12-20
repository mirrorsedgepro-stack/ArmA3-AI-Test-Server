// A3GM mod repairs: faults in other people's mods, put right from the server without changing their files.
// Server only, preInit (part 1 must stand before Antistasi loads the campaign).
// 1. [A3UE] Nimitz Support 3840985912 writes getFlagTexture for flagTexture in two functions. Neither compiles,
//    so both are undefined: the carrier's flag keeps the wrong texture and no player gets the deck menus.
//    The mod's own file is read, the one word changed, and the function set on the server and on every client,
//    only where it is missing: a repaired release of the mod is left alone.
// 2. FP-1 strike drones 3851868591: the autopilot looks 300 m ahead and climbs at most 5 m/s, so it flies into
//    slopes, and it never leaves a LOITER waypoint. Its public altitude (liutiy_apAlt) is raised in time for the
//    highest ground on the way and put back after it (it still climbs no faster than 5 m/s: a long slope steeper
//    than 1 in 10 beats it); a LOITER with a waypoint behind it is left once reached.
//   A3GM|modfix|nimitz|[functions set]
//   A3GM|modfix|fp1|retasked|grid
if (!isServer) exitWith {};

A3GM_fnc_fixNimitz = {
    private _set = [];
    {
        private _name = "A3UE_Nimitz_fnc_" + _x;
        private _file = format ["\x\a3ue_nimitz_support\addons\core\functions\fn_%1.sqf", _x];
        if (isNil _name && {fileExists _file}) then {
            missionNamespace setVariable [_name, compile ((preprocessFileLineNumbers _file) regexReplace ["getFlagTexture", "flagTexture"])];
            _set pushBack _x;
        };
    } forEach ["applyFactionFlag", "initDeckObjectsClient"];
    _set
};
private _set = call A3GM_fnc_fixNimitz;
if (_set isNotEqualTo []) then {
    diag_log text format ["A3GM|modfix|nimitz|%1", _set];
    [A3GM_fnc_fixNimitz, {
        call _this;
        if (!hasInterface) exitWith {};
        // the mod's own first pass over the deck may have run before this and found no function
        waitUntil { sleep 1; missionNamespace getVariable ["A3UE_Nimitz_active", false] };
        [missionNamespace getVariable ["A3UE_Nimitz_deckObjects", []]] call A3UE_Nimitz_fnc_initDeckObjectsClient;
    }] remoteExec ["spawn", -2, "A3GM_modfix_nimitz"];
};

// Autopilot altitude that clears the ground ahead of a drone by 80 m; never below the operator's own setting _base
A3GM_fnc_fp1Alt = {
    params ["_d", "_base"];
    (_d getVariable ["liutiy_apInfo", ["CLIMB", 0, 0, 0, 0]]) params ["_mode", "", "", "_dist"];
    private _len = switch (_mode) do { case "CLIMB": { 6000 }; case "ORBIT": { 1000 }; default { _dist min 6000 } };
    private _p = getPosASL _d;
    private _h = getDir _d;
    private _top = 0;
    for "_s" from 0 to _len step 100 do {
        _top = _top max getTerrainHeightASL [(_p select 0) + _s * sin _h, (_p select 1) + _s * cos _h];
    };
    // the autopilot holds its altitude above the higher of these two
    private _ref = 0 max getTerrainHeightASL _p max getTerrainHeightASL [(_p select 0) + 300 * sin _h, (_p select 1) + 300 * cos _h];
    _base max (ceil ((_top + 80 - _ref) / 25) * 25)
};

[] spawn {
    while { true } do {
        sleep 2;
        {
            private _d = _x;
            private _now = _d getVariable ["liutiy_apAlt", 150];
            // not the value set here last time: the operator has changed it
            if (_now != _d getVariable ["A3GM_fp1Set", -1]) then { _d setVariable ["A3GM_fp1Base", _now] };
            private _alt = [_d, _d getVariable ["A3GM_fp1Base", _now]] call A3GM_fnc_fp1Alt;
            if (_alt != _now) then {
                _d setVariable ["A3GM_fp1Set", _alt];
                _d setVariable ["liutiy_apAlt", _alt, true];
            };
            private _g = group driver _d;
            private _i = currentWaypoint _g;
            if (_i > 0 && {_i + 1 < count waypoints _g} && {waypointType [_g, _i] == "LOITER"}
                && {_d distance2D (waypointPosition [_g, _i]) < 200 + (600 max waypointLoiterRadius [_g, _i])}) then {
                // "spawn" to the owner's number: the mission's remote execution list drops setCurrentWaypoint itself, and a
                // group as the target is dropped without a word
                [[_g, _i + 1], { (_this select 0) setCurrentWaypoint _this }] remoteExec ["spawn", groupOwner _g];
                diag_log text format ["A3GM|modfix|fp1|retasked|%1", mapGridPosition (waypointPosition [_g, _i + 1])];
            };
        } forEach (allUnitsUAV select { alive _x && {_x getVariable ["liutiy_ap", false]} && {!isNull driver _x} });
    };
};
