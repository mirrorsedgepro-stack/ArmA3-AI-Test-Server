// What stands on the given ground. _args: [[[x, y], ...], metres]. One row per thing: [kind, class or model, position, variable name]
_args params ["_points", "_within"];
private _seen = createHashMap;
{
	private _p = [_x select 0, _x select 1, 0]; private _z = getTerrainHeightASL _p;
	{
		private _k = hashValue _x;
		if (!(_k in _seen) && { !(_x isKindOf "Logic") } && { !(_x isKindOf "CAManBase") } && { !(_x isKindOf "Animal") }) then {
			// on its ground plan, in its own frame, widened by the distance
			private _b = 0 boundingBoxReal _x; private _m = _x worldToModel ASLToAGL [_p select 0, _p select 1, _z];
			if ((_m select 0) >= ((_b select 0) select 0) - _within && { (_m select 0) <= ((_b select 1) select 0) + _within }
				&& { (_m select 1) >= ((_b select 0) select 1) - _within } && { (_m select 1) <= ((_b select 1) select 1) + _within }) then { _seen set [_k, _x] };
		};
	} forEach ((nearestTerrainObjects [_p, [], 40 + _within, false, true]) + (nearestObjects [_p, [], 40 + _within]));
	{
		private _i = getRoadInfo _x; private _a = _i select 6; private _d = (_i select 7) vectorDiff _a; _d set [2, 0];
		private _t = ((([_p select 0, _p select 1, 0] vectorDiff [_a select 0, _a select 1, 0]) vectorDotProduct _d) / ((_d vectorDotProduct _d) max 0.01)) max 0 min 1;
		if (_p distance2D (_a vectorAdd (_d vectorMultiply _t)) <= (_i select 1) / 2 + _within) then { _seen set [hashValue _x, _x] };
	} forEach (_p nearRoads (30 + _within));
} forEach _points;
private _rows = (values _seen) apply {
	private _road = getRoadInfo _x; private _o = _x;
	if ((_road select 0) != "") then { ["road", _road select 0, [getPosASL _o] call _round, ""] } else {
		[["object", "map object"] select (_o in nearestTerrainObjects [_o, [], 1, false, true]), _o call _name, [getPosASL _o] call _round, vehicleVarName _o] };
};
["thing", _rows, 10] call _send;
"ok"
