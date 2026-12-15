// The route the game plans for a wheeled vehicle, without driving it. _args: [[from [x, y], to [x, y]], ...], behaviours
// One row per leg and behaviour: [from, to, behaviour, length m, metres more than 20 m from any road, longest such stretch m, path every ~25 m]
_args params ["_legs", "_modes"];
// on a road, or within 20 m of one: a corner cut by a few metres is not a cross-country stretch
private _on = { isOnRoad [_this select 0, _this select 1, 0] || { count ([_this select 0, _this select 1, 0] nearRoads 20) > 0 } };
{
	_x params ["_from", "_to"];
	{
		// The answer comes by event, twice, and the second can come after the next leg has started: keep the first, by number.
		if (isNil "CHRT_paths") then { CHRT_paths = createHashMap; CHRT_pathn = 0 };
		CHRT_pathn = CHRT_pathn + 1; private _id = CHRT_pathn;
		private _agent = calculatePath ["car", _x, _from + [0], _to + [0]];
		_agent setVariable ["chrt_id", _id];
		_agent addEventHandler ["PathCalculated", { params ["_a", "_p"]; private _n = _a getVariable ["chrt_id", 0]; if !(_n in CHRT_paths) then { CHRT_paths set [_n, _p] } }];
		private _end = diag_tickTime + 30;
		waitUntil { sleep 0.2; _id in CHRT_paths || diag_tickTime > _end };
		private _path = CHRT_paths getOrDefault [_id, []];
		private _len = 0; private _off = 0; private _run = 0; private _worst = 0; private _thin = []; private _next = 0;
		for "_i" from 1 to (count _path - 1) do {
			private _p = _path select (_i - 1); private _q = _path select _i;
			private _d = _p distance2D _q;
			private _n = ceil (_d / 8) max 1;
			for "_k" from 1 to _n do {
				private _m = _p vectorAdd ((_q vectorDiff _p) vectorMultiply (_k / _n));
				if ((_m call _on)) then { _run = 0 } else { _off = _off + _d / _n; _run = _run + _d / _n; _worst = _worst max _run };
				if (_len + _d * _k / _n >= _next) then { _thin pushBack [round (_m select 0), round (_m select 1), (_m call _on)]; _next = _next + 25 };
			};
			_len = _len + _d;
		};
		["route", [_from, _to, _x, round _len, round _off, round _worst, _thin]] call CHRT_out;
	} forEach _modes;
} forEach _legs;
