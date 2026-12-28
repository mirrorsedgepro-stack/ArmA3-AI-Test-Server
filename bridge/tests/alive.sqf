// The ALIVE action on an ALiVE mission (generic build, docs/BRIDGE.md "Other game modes"): test/bed.py run bridge/tests/alive.sqf 60
// Prints step|[name, pass, text]; the value is PASS or FAIL.
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false } };
["registered", "ALIVE" in A3GM_actions, str ("ALIVE" in A3GM_actions)] call _step;
private _r = [] call A3GM_fnc_aliveState;
["state", _r select 0 && {"profiles=WEST:" in (_r select 1)} && {"opcom=" in (_r select 1)} && {count (_r select 1) < 1000}, _r select 1] call _step;
private _c = ["comps"] call A3GM_fnc_aliveState;
private _n = count (([missionNamespace getVariable ["ALiVE_PCOMPOSITIONS", [] call ALIVE_fnc_hashCreate], "compositions", [[], []]] call ALIVE_fnc_hashGet) select 0);
["comps", _c select 0 && {(format ["count=%1", _n]) in (_c select 1)} && {count (_c select 1) < 1000}, _c select 1] call _step;
["FAIL", "PASS"] select _ok
