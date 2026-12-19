// One person walks from A to B. _args: [from, to ([x, y] or [x, y, height above sea level]), seconds, behaviour, seconds between trace rows]
// A civilian, captive and unhurt, so a running campaign does not react to it.
_args params ["_from", "_to", "_limit", "_mode", "_dt"];
private _a = _from call _asl; private _b = _to call _asl;
private _g = createGroup [civilian, true]; private _u = _g createUnit ["C_man_1", [0, 0, 0], [], 0, "NONE"];
_u allowDamage false; _u setCaptive true; { _u disableAI _x } forEach ["AUTOCOMBAT", "TARGET", "AUTOTARGET", "FSM"]; _u setUnitPos "UP";
_g setBehaviourStrong _mode; _g setSpeedMode "FULL";
_u setDir (_a getDir _b); _u setPosASL _a; sleep 4;
private _p = getPosASL _u; private _s = [_p, _u] call _under; private _house = nearestBuilding _u;
["stand", [[_p] call _round, [(_p select 2) - (_a select 2)] call _round, [_p distance2D _a] call _round, alive _u, isTouchingGround _u, (_s select 1) call _name,
	if (!isNull _house && { _house distance2D _u < 15 }) then { typeOf _house } else { "" }]] call CHRT_out;
_g move (ASLToAGL _b); _u doMove (ASLToAGL _b);
private _t0 = time; private _best = _p distance _b; private _log = []; private _start = _p; private _moved = 0; private _still = 0; private _last = _p;
waitUntil {
	sleep _dt;
	_p = getPosASL _u; _best = _best min (_p distance _b); _moved = _moved max (_p distance _start);
	_still = if (_p distance _last < 0.05 * _dt) then { _still + _dt } else { 0 }; _last = _p;
	private _row = [[time - _t0] call _round, [_p select 0, 10] call _round, [_p select 1, 10] call _round, [_p select 2] call _round, round speed _u, true, [damage _u] call _round];
	if (_dt < 1) then { private _s = [_p, _u] call _under; _row append [[(_p select 2) - getTerrainHeightASL _p] call _round, [(_p select 2) - (_s select 0)] call _round, (_s select 1) call _name] };
	_log pushBack _row;
	// the engine can call a man "ready" at once when it finds no way: give the order again a few times before that counts
	if (_still > 8 && { _still % 10 < _dt }) then { _u doMove (ASLToAGL _b) };
	_p distance _b < 2.5 || { _p distance2D _b < 2.5 && { count _to < 3 } } || { time - _t0 > _limit } || { _still > 45 }
};
_p = getPosASL _u;
["walk", [_p distance _b < 2.5 || { _p distance2D _b < 2.5 && { count _to < 3 } }, round (time - _t0), round (_a distance _b), [_best, 10] call _round, [_p, 10] call _round, [_moved, 10] call _round, _p call _inSea]] call CHRT_out;
for "_i" from 0 to (count _log) - 1 step 100 do { ["trace", _log select [_i, 100]] call CHRT_out };
[_u] call _remove;
"ok"
