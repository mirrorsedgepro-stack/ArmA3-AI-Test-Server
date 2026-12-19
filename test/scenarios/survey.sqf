// The ground of a square window: heights on a grid, terrain objects, roads. _args: [x, y, half its size, step or 0, objects, roads]
_args params ["_cx", "_cy", "_r", "_step", "_objects", "_roads"];
private _cell = getTerrainInfo select 2; if (_step == 0) then { _step = _cell };
private _n = ceil (2 * _r / _step) + 1; private _x0 = _cx - _r; private _y0 = _cy - _r;
["grid", [_x0, _y0, _step, _n, _cell]] call CHRT_out;
for "_j" from 0 to _n - 1 do {
	private _row = [];
	isNil { for "_i" from 0 to _n - 1 do { _row pushBack ([getTerrainHeight [_x0 + _i * _step, _y0 + _j * _step], 1000] call _round) } };
	["h", [_j, _row]] call CHRT_out;
};
private _in = { abs ((_this select 0) - _cx) <= _r && { abs ((_this select 1) - _cy) <= _r } };
if (_objects) then {
	["o", ((nearestTerrainObjects [[_cx, _cy], [], _r * 1.42, false, true]) select { (getPosWorld _x) call _in }) apply {
		[(getModelInfo _x) select 0, [getPosWorld _x] call _round, [((0 boundingBoxReal _x) select 1) select 2, 10] call _round] }] call _send;
};
if (_roads) then {
	["r", ([_cx, _cy] nearRoads (_r * 1.42)) select { (getPosWorld _x) call _in } apply {
		private _i = getRoadInfo _x; [_i select 0, _i select 1, [_i select 6] call _round, [_i select 7] call _round] }] call _send;
};
"ok"
