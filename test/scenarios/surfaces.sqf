// Every surface a person could stand on, on a grid. _args: [x0, y0, columns, rows, step, top height above sea level]
// One row per line of the grid: ["s", [line, [[[height cm, 1: wall to the east + 2: wall to the north, what], ...], ...]]]; then ["things", names]
_args params ["_x0", "_y0", "_nx", "_ny", "_g", "_top"];
[[_x0 + _nx * _g / 2, _y0 + _ny * _g / 2], 50 + _g * (_nx max _ny)] call _load;
private _things = ["ground"]; private _index = createHashMap;
for "_j" from 0 to _ny - 1 do {
	private _row = [];
	isNil { for "_i" from 0 to _nx - 1 do {
		private _px = _x0 + _i * _g; private _py = _y0 + _j * _g; private _z = getTerrainHeightASL [_px, _py]; private _cell = [];
		{
			{
				_x params ["_p", "_n", "_o"];
				// up-facing; a surface seen by both levels of detail counts once; the seabed counts down to 1.2 m of water
				if (_n select 2 > 0.6 && { !isNull _o || { _z > -1.2 } } && { _cell findIf { abs ((_x select 0) - 100 * (_p select 2)) < 20 } < 0 }) then {
					private _k = 0; if (!isNull _o) then { private _h = hashValue _o; if !(_h in _index) then { private _c = _o call _name; private _f = _things find _c; _index set [_h, if (_f < 0) then { _things pushBack _c } else { _f }] }; _k = _index get _h };
					private _at = _p vectorAdd [0, 0, 1]; private _b = 0;
					if (lineIntersectsSurfaces [_at, _at vectorAdd [_g, 0, 0], objNull, objNull, true, 1, "GEOM", "NONE"] isNotEqualTo []) then { _b = 1 };
					if (lineIntersectsSurfaces [_at, _at vectorAdd [0, _g, 0], objNull, objNull, true, 1, "GEOM", "NONE"] isNotEqualTo []) then { _b = _b + 2 };
					_cell pushBack [round (100 * (_p select 2)), _b, _k];
				};
			} forEach lineIntersectsSurfaces [[_px, _py, _top], [_px, _py, _z - 1], objNull, objNull, true, 20, _x, "NONE"];
		} forEach ["ROADWAY", "GEOM"];
		_row pushBack _cell;
	} };
	["s", [_j, _row]] call CHRT_out;
	if (_j % 4 == 3) then { sleep 0.01 };
};
["things", _things] call CHRT_out;
"ok"
