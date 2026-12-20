// Furniture in buildings: is every piece there, does each standing one touch a surface, are the buildings' own places for men still free?
// _args: [rows, hung, tolerance m, keep, built, dip]. dip: [[row, metres], ...] added to the tolerance of those rows. built: name of a mission variable with a list of objects whose last ones are these pieces, made by the mod under test
// (then nothing is made or removed here). row: [class or model path, x, y, z of the model centre in the world, dir x, y, z, up x, y, z, kind 0 simple / 1 full / 2 full without simulation]
// hung: numbers of the rows that hang on a wall. Rows out: ["piece", [number, missing | standing | off | hung, name, gap to the nearest surface under it]], ["house", [class, position, places, [[place, piece], ...]]]
_args params ["_rows", "_hung", "_tol", "_keep", ["_built", ""], ["_dip", []]];
private _dips = createHashMapFromArray _dip;      // row -> metres between the drawn surface it stands on and the solid one that is measured here
{ deleteVehicle _x } forEach (missionNamespace getVariable ["CHRT_furniture", []]); CHRT_furniture = [];
private _list = missionNamespace getVariable [_built, []];
if (_built != "" && { count _list < count _rows }) exitWith { ["piece", []] call CHRT_out; "ok" };
private _made = if (_built != "") then { _list select [(count _list) - (count _rows), count _rows] } else { _rows apply {
	_x params ["_c", "_px", "_py", "_pz", "_dx", "_dy", "_dz", "_ux", "_uy", "_uz", ["_kind", 0]];
	private _o = objNull;
	if (_kind == 0) then {
		_o = createSimpleObject [_c, [_px, _py, _pz]];
		if (isNull _o && { isClass (configFile >> "CfgVehicles" >> _c) }) then {      // a class without simple-object data: its model
			private _m = getText (configFile >> "CfgVehicles" >> _c >> "model");
			if (_m select [0, 1] == "\") then { _m = _m select [1] };
			if !(_m regexMatch ".*\.p3d") then { _m = _m + ".p3d" };
			_o = createSimpleObject [_m, [_px, _py, _pz]];
		};
	} else {
		_o = createVehicle [_c, [_px, _py, 0], [], 0, "CAN_COLLIDE"];
		if (_kind == 2) then { _o enableSimulationGlobal false };
		_o allowDamage false;
	};
	if (!isNull _o) then { _o setVectorDirAndUp [[_dx, _dy, _dz], [_ux, _uy, _uz]]; _o setPosWorld [_px, _py, _pz] };
	_o
} };
if (_built == "") then { CHRT_furniture = _made; sleep 1 };
private _out = [];
{
	private _o = _x; private _i = _forEachIndex;
	// a piece of the mod under test must also be where the file says
	if (isNull _o || { ((getModelInfo _o) select 0) == "" } || { (getPosWorld _o) distance ((_rows select _i) select [1, 3]) > 0.05 }) then { _out pushBack [_i, "missing", (_rows select _i) select 0, 0] } else {
		(0 boundingBoxReal _o) params ["_lo", "_hi"];
		private _c = [((_lo select 0) + (_hi select 0)) / 2, ((_lo select 1) + (_hi select 1)) / 2];
		// the middle and four points of its foot: the nearest thing under each, from 25 cm above its lowest point
		private _gaps = [[0, 0], [0.35, 0.35], [-0.35, 0.35], [0.35, -0.35], [-0.35, -0.35]] apply {
			private _p = _o modelToWorldWorld [(_c select 0) + (_x select 0) * ((_hi select 0) - (_lo select 0)), (_c select 1) + (_x select 1) * ((_hi select 1) - (_lo select 1)), _lo select 2];
			// the solid shape and the surface men walk on differ by up to 20 cm in some houses: the nearer one counts
			selectMin (["GEOM", "ROADWAY"] apply {
				private _h = lineIntersectsSurfaces [_p vectorAdd [0, 0, 0.25], _p vectorAdd [0, 0, -1.5], _o, objNull, true, 1, _x, "VIEW"];
				if (_h isEqualTo []) then { 9 } else { abs ((_p select 2) - (((_h select 0) select 0) select 2)) }
			})
		};
		private _g = selectMin _gaps;
		_out pushBack [_i, if (_i in _hung) then { "hung" } else { ["standing", "off"] select (_g > _tol + (_dips getOrDefault [_i, 0])) }, _o call _name, [_g] call _round];
	};
} forEach _made;
["piece", _out, 40] call _send;
private _houses = [];
{ { if (!(_x in _made) && { (_x buildingPos -1) isNotEqualTo [] }) then { _houses pushBackUnique _x } } forEach (nearestObjects [_x, ["House"], 40]) } forEach (_made select { !isNull _x });
{
	private _b = _x; private _taken = [];
	{
		private _p = AGLToASL _x;      // a man standing there, hips to head
		private _t = (lineIntersectsSurfaces [_p vectorAdd [0, 0, 1.6], _p vectorAdd [0, 0, 0.3], _b, objNull, true, 3, "GEOM", "VIEW"]) select { (_x select 2) in _made };
		if (_t isNotEqualTo []) then { _taken pushBack [_forEachIndex, ((_t select 0) select 2) call _name] };
	} forEach (_b buildingPos -1);
	["house", [_b call _name, [getPosASL _b] call _round, count (_b buildingPos -1), _taken]] call CHRT_out;
} forEach _houses;
if (!_keep && { _built == "" }) then { { deleteVehicle _x } forEach _made; CHRT_furniture = [] };
"ok"
