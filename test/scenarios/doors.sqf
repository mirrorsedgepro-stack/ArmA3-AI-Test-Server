// The way through doorways. _args: [[[x1, y1, x2, y2], ...], floor height above sea level or false]
// One row per door: [line, floor height, [floor every 0.1 m, cm against the start, "x" a hole], [[metres along, left, right], ...], what stands across it]
_args params ["_doors", "_floor"];
{
	_x params ["_x1", "_y1", "_x2", "_y2"];
	[_x, 50] call _load;
	private _z = if (_floor isEqualType 0) then { _floor } else { ([[_x1, _y1, (getTerrainHeightASL [_x1, _y1]) + 1.2]] call _under) select 0 };
	private _a = [_x1, _y1, _z]; private _b = [_x2, _y2, _z]; private _len = _a distance _b; private _dir = _a vectorFromTo _b; private _side = [_dir select 1, -(_dir select 0), 0];
	// a closed door is not a fault: open every door of the building while measuring
	private _house = nearestBuilding ASLToAGL _a; private _opened = [];
	if (!isNull _house && { _house distance2D _a < 40 }) then {
		{ if ("door" in toLower _x && { _house animationSourcePhase _x < 0.5 }) then { _opened pushBack _x; _house animateSource [_x, 1, true] } } forEach (animationNames _house);
		{ if ("door" in toLower _x && { _house animationPhase _x < 0.5 }) then { _opened pushBackUnique _x; _house animate [_x, 1, true] } } forEach (animationNames _house);
		sleep 1;
	};
	private _prof = [];
	for "_t" from 0 to _len step 0.1 do {
		private _s = [_a vectorAdd (_dir vectorMultiply _t) vectorAdd [0, 0, 0.4], objNull, 2] call _under;
		_prof pushBack (if (_s select 0 < -9000) then { "x" } else { round (100 * ((_s select 0) - _z)) });
	};
	private _wide = [];
	for "_t" from 0 to _len step 0.1 do {
		private _c = _a vectorAdd (_dir vectorMultiply _t) vectorAdd [0, 0, 1];
		private _w = [-1, 1] apply {
			private _h = lineIntersectsSurfaces [_c, _c vectorAdd (_side vectorMultiply (_x * 4)), objNull, objNull, true, 1, "GEOM", "NONE"];
			if (_h isEqualTo []) then { 4 } else { [((_h select 0) select 0) distance _c] call _round } };
		_wide pushBack [[_t, 10] call _round, _w select 0, _w select 1];
	};
	private _across = [];
	{
		private _h = lineIntersectsSurfaces [_a vectorAdd [0, 0, _x], _b vectorAdd [0, 0, _x], objNull, objNull, true, 1, "GEOM", "NONE"];
		if (_h isNotEqualTo []) then { _across pushBack [_x, ((_h select 0) select 2) call _name] };
	} forEach [0.5, 1, 1.7];
	{ _house animateSource [_x, 0, true]; _house animate [_x, 0, true] } forEach _opened;
	["door", [_x, [_z] call _round, _prof, _wide, _across]] call CHRT_out;
} forEach _doors;
"ok"
