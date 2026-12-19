// Floor plans of object classes, in each object's own frame: floor (ROADWAY), walls (GEOM, 1 m above the floor). _args: [[class, ...], grid step]
// Rows per class: ["piece", [class, box min, box max, x0, y0, columns, rows, step, commonest floor height, ceiling, ladders]], ["floor", [class, line, heights cm or ""]], ["walls", [class, [[x, y], ...]]]; or ["nothing", class]
_args params ["_classes", "_s"];
{
	private _c = _x;
	private _o = if (isClass (configFile >> "CfgVehicles" >> _c)) then { createVehicle [_c, [200, 200, 0], [], 0, "CAN_COLLIDE"] } else { objNull };
	if (isNull _o) then { ["nothing", _c] call CHRT_out; continue };
	_o setPosWorld [200, 200, 600]; _o setVectorDirAndUp [[0, 1, 0], [0, 0, 1]]; _o enableSimulation false; _o allowDamage false; sleep 0.3;
	(0 boundingBoxReal _o) params ["_mn", "_mx"];
	if (_mn distance _mx < 0.2) then { ["nothing", _c] call CHRT_out; deleteVehicle _o; continue };
	private _x0 = (floor ((_mn select 0) / _s)) * _s - 0.6; private _y0 = (floor ((_mn select 1) / _s)) * _s - 0.6;
	private _nx = ceil (((_mx select 0) - _x0 + 0.6) / _s); private _ny = ceil (((_mx select 1) - _y0 + 0.6) / _s);
	private _hist = createHashMap; private _floor = [];
	for "_j" from 0 to _ny - 1 do {
		private _row = [];
		isNil { for "_i" from 0 to _nx - 1 do {
			private _px = _x0 + _i * _s; private _py = _y0 + _j * _s;
			// the lowest walkable surface of this object
			private _h = (lineIntersectsSurfaces [_o modelToWorldWorld [_px, _py, (_mx select 2) + 0.5], _o modelToWorldWorld [_px, _py, (_mn select 2) - 0.5], objNull, objNull, true, 50, "ROADWAY", "NONE", false]) select { (_x select 2) isEqualTo _o };
			if (_h isEqualTo []) then { _row pushBack "" } else {
				private _z = (_o worldToModel ASLToAGL ((_h select -1) select 0)) select 2;
				_row pushBack round (100 * _z); private _k = [_z, 10] call _round; _hist set [_k, (_hist getOrDefault [_k, 0]) + 1];
			};
		} };
		_floor pushBack _row;
	};
	private _fz = 0; private _best = 0; { if (_y > _best) then { _best = _y; _fz = _x } } forEach _hist;
	private _walls = createHashMap;
	private _cast = {
		{
			if ((_x select 2) isEqualTo _o) then {
				private _m = _o worldToModel ASLToAGL (_x select 0); _walls set [[round (((_m select 0) - _x0) / _s), round (((_m select 1) - _y0) / _s)], true] };
		} forEach lineIntersectsSurfaces [_o modelToWorldWorld (_this select 0), _o modelToWorldWorld (_this select 1), objNull, objNull, true, 50, "GEOM", "NONE", false];
	};
	private _xb = _x0 + _nx * _s; private _yb = _y0 + _ny * _s; private _z = _fz + 1;
	isNil {
		for "_j" from 0 to _ny - 1 do { private _py = _y0 + _j * _s; [[_x0, _py, _z], [_xb, _py, _z]] call _cast; [[_xb, _py, _z], [_x0, _py, _z]] call _cast };
		for "_i" from 0 to _nx - 1 do { private _px = _x0 + _i * _s; [[_px, _y0, _z], [_px, _yb, _z]] call _cast; [[_px, _yb, _z], [_px, _y0, _z]] call _cast };
	};
	private _up = lineIntersectsSurfaces [_o modelToWorldWorld [0, 0, _fz + 0.3], _o modelToWorldWorld [0, 0, (_mx select 2) + 1], objNull, objNull, true, 1, "GEOM", "VIEW", false];
	private _ceil = if (_up isEqualTo []) then { -1 } else { [(_o worldToModel ASLToAGL ((_up select 0) select 0)) select 2] call _round };
	["piece", [_c, [_mn] call _round, [_mx] call _round, [_x0] call _round, [_y0] call _round, _nx, _ny, _s, _fz, _ceil, getArray (configOf _o >> "ladders")]] call CHRT_out;
	{ ["floor", [_c, _forEachIndex, _x]] call CHRT_out } forEach _floor;
	["walls", [_c, keys _walls]] call CHRT_out;
	deleteVehicle _o;
} forEach _classes;
"ok"
