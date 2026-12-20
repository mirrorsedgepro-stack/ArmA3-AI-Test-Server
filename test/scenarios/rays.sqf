// A picture from rays. _args: ["top", [x, y], [half width, half height], [step]] straight down, or ["eye", from, at (both above sea level), [field of view deg, columns, rows]]
// Rows, top line first: ["p", [line, [[distance dm, light 0-99, thing], ...]]]; then ["things", [[name, kind], ...]]; kinds: sky, ground, water, person, map object, added object
_args params ["_mode", "_from", "_at", "_how"];
private _things = [["sky", "sky"], ["ground", "ground"], ["water", "water"]]; private _index = createHashMap; private _known = createHashMap;
private _kind = {
	private _k = hashValue _this;
	if (_k in _index) exitWith { _index get _k };
	private _e = [_this call _name, if (_this isKindOf "CAManBase") then { "person" } else { ["added object", "map object"] select (_this in nearestTerrainObjects [_this, [], 1, false, true]) }];
	private _i = _things find _e; if (_i < 0) then { _i = _things pushBack _e };
	_index set [_k, _i]; _i
};
private ["_ray", "_s", "_f", "_r", "_u", "_t"]; private _w = 0; private _h = 0;
if (_mode == "top") then {
	_s = _how select 0; _w = floor (2 * (_at select 0) / _s) + 1; _h = floor (2 * (_at select 1) / _s) + 1;
	_ray = { private _p = [(_from select 0) - (_at select 0) + _i * _s, (_from select 1) + (_at select 1) - _j * _s]; private _z = (getTerrainHeightASL _p) max 0; [_p + [_z + 200], _p + [_z min (getTerrainHeightASL _p) - 5]] };
} else {
	_how params ["_fov", "_cols", "_lines"]; _w = _cols; _h = _lines;
	_f = vectorNormalized (_at vectorDiff _from); _r = vectorNormalized (_f vectorCrossProduct [0, 0, 1]); _u = _r vectorCrossProduct _f; _t = tan (_fov / 2);
	_ray = {
		private _d = _f vectorAdd (_r vectorMultiply (_t * (2 * (_i + 0.5) / _w - 1))) vectorAdd (_u vectorMultiply (_t * (_h / _w) * (1 - 2 * (_j + 0.5) / _h)));
		[_from, _from vectorAdd ((vectorNormalized _d) vectorMultiply 3000)]
	};
};
// map objects further than 1 km from the eye may be missing in the picture
[_from, if (_mode == "top") then { 50 + 1.42 * ((_at select 0) max (_at select 1)) } else { 1000 }] call _load;
private _sun = vectorNormalized [-0.5, -0.4, 0.8]; private _t0 = diag_tickTime;
["size", [_w, _h]] call CHRT_out;
for "_j" from 0 to _h - 1 do {
	private _line = [];
	isNil { for "_i" from 0 to _w - 1 do {
		(call _ray) params ["_a", "_b"];
		private _hit = lineIntersectsSurfaces [_a, _b, objNull, objNull, true, 1, "VIEW", "GEOM"];
		private _pix = [0, 0, 0];
		if (_hit isNotEqualTo []) then {
			(_hit select 0) params ["_p", "_n", "_o"];
			_pix = [round (10 * (_a distance _p)), round (99 * ((0.35 + 0.65 * ((_n vectorDotProduct _sun) max 0)) min 1)), if (isNull _o) then { 1 } else { _o call _kind }];
		};
		// the sea has no surface for a ray: where it goes below height 0 first, it is water
		if ((_b select 2) < 0 && { (_a select 2) > 0 } && { _hit isEqualTo [] || { (((_hit select 0) select 0) select 2) < 0 } }) then {
			_pix = [round (10 * (_a distance _b) * (_a select 2) / ((_a select 2) - (_b select 2))), 60, 2] };
		_line pushBack _pix;
	} };
	["p", [_j, _line]] call CHRT_out;
	if (_j % 4 == 3) then { sleep 0.01 };      // a few lines per frame
};
["things", _things] call CHRT_out;
["took", diag_tickTime - _t0] call CHRT_out;
"ok"
