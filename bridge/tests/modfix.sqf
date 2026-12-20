// Repairs of other mods (fn_modfix.sqf): test/bed.py run bridge/tests/modfix.sqf 400
// 1. Nimitz: both functions exist, and on a campaign with a carrier its flag shows the rebels' texture.
// 2. FP-1 over high ground: four drones on routes where the mod's autopilot, worked out from its own numbers
//    (150 m over the ground, 300 m look ahead, 5 m/s climb), hits a slope that can be cleared at its climb rate. All must get over.
// 3. FP-1 with MOVE behind a LOITER: the loiter is reached, then left.
// On a bridge without fn_modfix they fail: that is the fault they repair.
// Prints step|[name, pass, text]; the value is PASS or FAIL.
if (isNil "serverInitDone") exitWith { ["step", ["campaign", false, "no campaign: run scenario campaign first"]] call CHRT_out; "FAIL" };
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false }; _pass };

// 1.
if (isClass (configFile >> "CfgPatches" >> "a3ue_nimitz_support_core") || {fileExists "\x\a3ue_nimitz_support\addons\core\functions\fn_applyFactionFlag.sqf"}) then {
    private _missing = ["applyFactionFlag", "initDeckObjectsClient"] select { isNil ("A3UE_Nimitz_fnc_" + _x) };
    ["nimitz functions", _missing isEqualTo [], format ["undefined: %1", _missing]] call _step;
    if (missionNamespace getVariable ["A3UE_Nimitz_active", false]) then {
        private _deck = A3UE_Nimitz_deckObjects select { !isNull _x };
        private _flag = _deck select { (_x getVariable ["A3UE_Nimitz_role", ""]) == "flag" };
        ["nimitz deck", count _deck > 1 && {_flag isNotEqualTo []}, format ["%1 objects", count _deck]] call _step;
        private _tex = _flag apply { [_x getVariable ["A3UE_Nimitz_flagTexture", ""], flagTexture _x] };
        ["nimitz flag", _tex isNotEqualTo [] && {(_tex select 0 select 0) isNotEqualTo ""}, str _tex] call _step;
    } else { ["step", ["nimitz deck", true, "this campaign has no carrier: not tested"]] call CHRT_out };
};

// 2. the autopilot worked out along a straight line, one step = 1 s at 57 m/s: metres flown before it hits, or -1
private _hits = {
    params ["_from", "_dir", "_len"];
    private _t = { 0 max getTerrainHeightASL (_from getPos [_this, _dir]) };
    private _z = (0 call _t) + 150;
    private _r = -1;
    for "_s" from 0 to _len step 57 do {
        private _g = _s call _t;
        if (_z - _g < 1.5) exitWith { _r = _s };
        _z = _z + (((150 - (_z - (_g max ((_s + 300) call _t)))) * 0.25) max -5 min 5);
    };
    _r
};
// can it be cleared at all, climbing at 5 m/s (51 m/s forward) from the start, 75 m up?
private _clear = {
    params ["_from", "_dir", "_len"];
    private _z = 75 + (0 max getTerrainHeightASL _from);
    private _can = true;
    for "_s" from 0 to _len step 100 do {
        if ((0 max getTerrainHeightASL (_from getPos [_s, _dir])) + 30 > _z + 5 * _s / 51) exitWith { _can = false };
    };
    _can
};
private _routes = [];
isNil {   // in one go: a scheduled script gets 3 ms a frame
for "_x0" from 1500 to worldSize - 1500 step 700 do {
    for "_y0" from 1500 to worldSize - 1500 step 700 do {
        {
            private _end = [_x0, _y0] getPos [5000, _x];
            if (count _routes < 4 && {selectMin [_end select 0, _end select 1] > 300} && {selectMax [_end select 0, _end select 1] < worldSize - 300}
                && {_routes findIf { (_x select 0) distance2D [_x0, _y0] < 2500 } < 0}) then {
                private _h = [[_x0, _y0], _x, 5000] call _hits;
                // not a wall right after the start: 2 km for the climb
                if (_h > 2000 && {[[_x0, _y0], _x, 5000] call _clear}) then { _routes pushBack [[_x0, _y0], _x, _h] };
            };
        } forEach [0, 45, 90, 135, 180, 225, 270, 315];
    };
};
};
["routes", _routes] call CHRT_out;
private _launch = {
    params ["_from", "_dir"];
    private _d = createVehicle ["liutiy_kamikaze_uav_ind", [_from select 0, _from select 1, 150], [], 0, "FLY"];
    _d setDir _dir;
    _d setPosATL [_from select 0, _from select 1, 150];
    createVehicleCrew _d;
    { _x setCaptive true } forEach crew _d;
    _d
};
private _drones = [];
if (isClass (configFile >> "CfgVehicles" >> "liutiy_kamikaze_uav_ind")) then {
    _drones = _routes apply {
        _x params ["_from", "_dir", "_h"];
        private _d = [_from, _dir] call _launch;
        private _to = _from getPos [5000, _dir];
        (group driver _d) addWaypoint [_to, 0];
        [_d, _from, _to, _h, 1e6, -1]     // drone, from, to, predicted hit, lowest height over the ground, flown when lost
    };
    // 3. beside them, over the first route's start
    private _c = _routes select 0 select 0;
    private _l = [_c, 180] call _launch;
    private _g = group driver _l;
    private _w = _g addWaypoint [_c getPos [1500, 180], 0]; _w setWaypointType "LOITER"; _w setWaypointLoiterRadius 400;
    _g addWaypoint [_c, 0];
    private _near = 1e6; private _seenLoiter = false;

    private _end = time + 150;
    waitUntil {
        sleep 0.5;
        {
            _x params ["_d", "_from", "_to", "", "_low", "_lost"];
            if (alive _d) then {
                _x set [4, _low min ((getPosASL _d select 2) - (0 max getTerrainHeightASL getPosASL _d))];
                _x set [6, round (_from distance2D _d)];
                if (_d distance2D _to < 300) then { _x set [5, 0] };
            } else { if (_lost < 0) then { _x set [5, 1 max (_x param [6, 1])] } };
        } forEach _drones;
        if (currentWaypoint _g == 1 && {_l distance2D waypointPosition [_g, 1] < 1000}) then { _seenLoiter = true };
        if (currentWaypoint _g == 2 && {alive _l}) then { _near = _near min (_l distance2D _c) };
        time > _end || {_drones findIf { (_x select 5) < 0 } < 0 && {_near < 300}}
    };
    {
        _x params ["_d", "_from", "", "_h", "_low", "_lost"];
        ["fp1 over high ground", _lost == 0, format ["from %1: %2, lowest %3 m over the ground (old autopilot hits after %4 m)", _from,
            ["still flying, not there", "arrived", format ["lost after %1 m", _lost]] select (1 + (_lost min 1)), round _low, _h]] call _step;
        { deleteVehicle _x } forEach crew _d; deleteVehicle _d;
    } forEach _drones;
    ["fp1 leaves a loiter", _seenLoiter && {_near < 300}, format ["loiter reached %1, then waypoint %2 of %3, closest to it %4 m", _seenLoiter, currentWaypoint _g, count waypoints _g, round _near]] call _step;
    { deleteVehicle _x } forEach crew _l; deleteVehicle _l;
} else { ["step", ["fp1", true, "mod not loaded: not tested"]] call CHRT_out };
["FAIL", "PASS"] select _ok
