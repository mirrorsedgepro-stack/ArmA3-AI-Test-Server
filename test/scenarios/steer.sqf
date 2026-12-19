// A vehicle driven along given points, without the route planner. _args: [[[x, y] or [x, y, height above sea level], ...], class, km/h, seconds]
_args params ["_points", "_class", "_speed", "_limit"];
private _heights = _points apply { count _x > 2 };
{ [_x, 60] call _load } forEach _points;
// where no height is given: the surface there, of an object or the ground
private _line = _points apply { if (count _x > 2) then { _x } else { private _s = [[_x select 0, _x select 1, ((getTerrainHeightASL _x) max 0) + 60], objNull, 200] call _under; [_x select 0, _x select 1, _s select 0] } };
// a point every 10 m at most
private _path = [_line select 0];
for "_i" from 1 to (count _line) - 1 do {
	private _p = _line select (_i - 1); private _d = (_line select _i) vectorDiff _p; private _n = ceil ((vectorMagnitude _d) / 10) max 1;
	for "_k" from 1 to _n do { _path pushBack (_p vectorAdd (_d vectorMultiply (_k / _n))) };
};
private _a = _path select 0; private _b = _path select -1;
private _v = createVehicle [_class, [0, 0, 500], [], 0, "CAN_COLLIDE"]; _v enableSimulation false;
// on the deck itself: wheels set inside a surface throw the vehicle through the air
private _deck = [_a vectorAdd [0, 0, 1], objNull, 2.5] call _under; if ((_deck select 0) > -9000) then { _a = [_a select 0, _a select 1, _deck select 0] };
_v setDir (_a getDir (_path select 1)); _v setPosASL (_a vectorAdd [0, 0, 0.3]); _v setVectorUp [0, 0, 1];
private _g = createVehicleCrew _v; { _x disableAI "AUTOCOMBAT"; _x disableAI "TARGET"; _x setCaptive true } forEach crew _v;
_g setBehaviourStrong "CARELESS"; _v enableSimulation true; sleep 2;
private _d0 = damage _v; _v limitSpeed _speed; _v setDriveOnPath (_path apply { (ASLToAGL _x) + [_speed / 3.6] });
private _t0 = time; private _log = []; private _slow = 0; private _why = "";
waitUntil {
	sleep 0.5;
	private _p = getPosASL _v; private _s = [_p vectorAdd [0, 0, 0.5], _v, 60] call _under;
	_log pushBack [[time - _t0, 10] call _round, [_p select 0, 10] call _round, [_p select 1, 10] call _round, [(_p select 2)] call _round, round speed _v, isOnRoad _p || { count (_p nearRoads 20) > 0 }, [selectMax ([damage _v] + ((getAllHitPointsDamage _v) param [2, []]))] call _round,
		[_s select 0] call _round, (_s select 1) call _name];
	_slow = if (abs speed _v < 2) then { _slow + 0.5 } else { 0 };
	_why = call {
		if (_p distance2D _b < 10) exitWith { "arrived" };
		if (!alive _v) exitWith { "destroyed" };
		if (_p call _inSea && { (_p select 2) < -0.5 }) exitWith { "in water" };
		if (_slow > 20) exitWith { "stood still for 20 s" };
		if (time - _t0 > _limit) exitWith { "time limit" };
		""
	};
	_why != ""
};
["steer", [_why, round (time - _t0), round (_a distance2D _b), [getPosASL _v, 10] call _round, [damage _v] call _round, _line apply { [_x] call _round }]] call CHRT_out;
for "_i" from 0 to (count _log) - 1 step 60 do { ["trace", _log select [_i, 60]] call CHRT_out };
private _crew = crew _v; _crew call _remove; deleteVehicle _v;
"ok"
