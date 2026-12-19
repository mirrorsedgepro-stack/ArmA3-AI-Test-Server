// Where a unit lands that a script creates "on the ground". _args: [[x, y], ...]
// One row per place: [place, terrain height, [[way, height, above terrain, stands on, metres moved, over his head, metres above], ...]]
{
	private _p = [_x select 0, _x select 1, 0]; private _g = createGroup [civilian, true]; private _us = [];
	[_p, 50] call _load;
	private _ways = [
		["createUnit", { _g createUnit ["C_man_1", _p, [], 0, "NONE"] }],
		["setPos", { private _u = _g createUnit ["C_man_1", [0, 0, 0], [], 0, "NONE"]; _u setPos _p; _u }],
		["setPosATL", { private _u = _g createUnit ["C_man_1", [0, 0, 0], [], 0, "NONE"]; _u setPosATL _p; _u }],
		["setVehiclePosition", { private _u = _g createUnit ["C_man_1", [0, 0, 0], [], 0, "NONE"]; _u setVehiclePosition [_p, [], 0, "NONE"]; _u }]
	] apply {
		_x params ["_way", "_make"];
		private _u = call _make; _u allowDamage false; _u setCaptive true; _u disableAI "MOVE"; _us pushBack _u; sleep 2;
		private _q = getPosASL _u; private _s = [_q, _u] call _under; private _o = [_q, _u] call _over;
		private _row = [_way, [_q select 2] call _round, [(_q select 2) - getTerrainHeightASL _q] call _round, (_s select 1) call _name, [_q distance2D _p] call _round, if (_o select 0 < 99) then { (_o select 1) call _name } else { "" }, [_o select 0] call _round];
		_u setPosASL [0, 0, 1000]; _row      // out of the way of the next one
	};
	_us call _remove;
	["drop", [[_p select 0, _p select 1], [getTerrainHeightASL _p] call _round, _ways]] call CHRT_out;
} forEach _args;
"ok"
