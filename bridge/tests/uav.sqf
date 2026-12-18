// UAV retasking on the test server: test/bed.py run bridge/tests/uav.sqf 600
// 1. "old": a UAV set up the way the UAV support did before the fix (one LOITER waypoint), then a waypoint added
//    after it, as the UAV terminal does: does it ever fly there? (expected: no; that was the bug)
// 2. "bridge": the UAV support itself for a stand-in caller ("@grid"): can the caller's terminal connect, and does
//    the UAV fly to a waypoint added after its loiter?
// 3. "fp1": the FP-1 strike drones of the mod that is loaded: their side, and whether a rebel's terminal connects.
// Prints step|[name, pass, text]; the value is PASS or FAIL (part 3 only reports).
if (isNil "serverInitDone") exitWith { ["step", ["campaign", false, "no campaign: run scenario campaign first"]] call CHRT_out; "FAIL" };
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false }; _pass };
private _side = missionNamespace getVariable ["teamPlayer", independent];
private _hq = markerPos "Synd_HQ";
// the HQ can be near the map's edge: the stand-in's grid must be on the map
private _pos = [];
waitUntil {
    _pos = [_hq, 1500, 2500, 5, 0, 0.25, 0] call BIS_fnc_findSafePos;
    selectMin [_pos select 0, _pos select 1] > 50 && {selectMax [_pos select 0, _pos select 1] < worldSize - 50}
};
private _far = _pos getPos [3000, _pos getDir _hq];
// flies towards _to for up to _t s: [came within 600 m, metres at start, metres at end]
private _follows = {
    params ["_uav", "_to", "_t"];
    private _d0 = _uav distance2D _to;
    private _end = time + _t;
    waitUntil { sleep 2; !alive _uav || {_uav distance2D _to < 600} || {time > _end} };
    [alive _uav && {_uav distance2D _to < 600 || {(_d0 - (_uav distance2D _to)) > 1500}}, round _d0, round (_uav distance2D _to)]
};

// 1. the old set-up
private _old = createVehicle ["O_UAV_02_CAS_F", (_pos getPos [1500, 90]) vectorAdd [0, 0, 450], [], 0, "FLY"];
createVehicleCrew _old;
private _og = createGroup [_side, true];
(crew _old) joinSilent _og;
_old flyInHeight 450;
private _ow = _og addWaypoint [_pos, 0];
_ow setWaypointType "LOITER"; _ow setWaypointLoiterType "CIRCLE_L"; _ow setWaypointLoiterRadius 600;
sleep 30;
_og addWaypoint [_far, 0];
private _r = [_old, _far, 90] call _follows;
["old loiter keeps it", !(_r select 0), format ["waypoint added after the loiter: %1 m away at the start, %2 m after 90 s, current waypoint %3 of %4 (stays on the loiter: the bug)",
    _r select 1, _r select 2, currentWaypoint _og, count waypoints _og]] call _step;
{ deleteVehicle _x } forEach crew _old; deleteVehicle _old;

// 2. the UAV support as it is now
private _uavs0 = allUnitsUAV;
private _res = ["uavtest", "@" + mapGridPosition _pos] call A3GM_fnc_uav;
private _uav = (allUnitsUAV - _uavs0) param [0, objNull];
["uav called", _res select 0, _res select 1] call _step;
sleep 2;
private _caller = (allUnits select { _x getVariable ["A3GM_standin", false] && {_x distance2D _pos < 50} }) param [0, objNull];
_caller allowDamage false;
private _t0 = time;
waitUntil { sleep 2; isNull _uav || {_uav distance2D _pos < 900} || {time - _t0 > 120} };
sleep 5;
private _terminal = (assignedItems _caller) select { "uavterminal" in toLower _x };
private _conn = _caller isUAVConnectable [_uav, true];
private _did = _caller connectTerminalToUAV _uav;
["terminal connects", _conn && {_did}, format ["UAV %1 (side %2), caller side %3 with %4: connectable %5, connected %6",
    typeOf _uav, side _uav, side group _caller, _terminal, _conn, _did]] call _step;
private _g = group driver _uav;
private _n = count waypoints _g;
_g addWaypoint [_far, 0];
_r = [_uav, _far, 90] call _follows;
["retasked", _r select 0, format ["waypoint added after the loiter: %1 m away, %2 m after up to 90 s, current waypoint %3 of %4",
    _r select 1, _r select 2, currentWaypoint _g, count waypoints _g]] call _step;
["uavtest"] call A3GM_fnc_cancel;

// 3. FP-1 drones (report only)
private _fp = ("getNumber (_x >> 'isUav') == 1 && {getNumber (_x >> 'scope') == 2} && {('fp-1' in toLower getText (_x >> 'displayName')) || {'liutiy' in toLower configName _x}}" configClasses (configFile >> "CfgVehicles")) apply { configName _x };
["fp1 classes", true, format ["%1: %2", count _fp, _fp apply { [_x, getNumber (configFile >> "CfgVehicles" >> _x >> "side"), getText (configFile >> "CfgVehicles" >> _x >> "crew")] }]] call _step;
if (_fp isNotEqualTo []) then {
    // the caller's own side's class when the mod has one (rebels buy the _ind kit)
    private _mine = _fp select { getNumber (configFile >> "CfgVehicles" >> _x >> "side") == ((side group _caller) call BIS_fnc_sideID) };
    private _d = createVehicle [(_mine + _fp) select 0, (_caller getPos [600, 0]) vectorAdd [0, 0, 300], [], 0, "FLY"];
    createVehicleCrew _d;
    sleep 2;
    private _found = [];
    {
        _caller linkItem _x;
        sleep 0.5;
        _found pushBack [_x, _caller isUAVConnectable [_d, true]];
    } forEach ["I_UavTerminal", "B_UavTerminal", "O_UavTerminal"];
    ["fp1 connect", true, format ["%1 crewed as side %2 (group %3): terminals connectable %4", typeOf _d, side _d, side group driver _d, _found]] call _step;
    { deleteVehicle _x } forEach crew _d; deleteVehicle _d;
};
deleteVehicle _caller;
["PASS", "FAIL"] select !_ok
