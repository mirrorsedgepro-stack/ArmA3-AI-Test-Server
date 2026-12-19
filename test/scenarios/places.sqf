// Names or [x, y] -> positions, moved to the nearest road. _args: [[name or [x, y], ...], furthest road m (0: leave them where they are)]
// One row each, in order: [name, found as, [x, y], metres moved (-1: no road within 1 km)]
_args params ["_places", "_snap"];
{
	private _as = "position"; private _label = ""; private _p = _x;
	if (_x isEqualType "") then {
		_label = _x; _as = "marker"; _p = getMarkerPos _x;
		if (_p isEqualTo [0, 0, 0]) then {
			_as = "";
			{ if (toLower (configName _x) == toLower _label || { toLower (getText (_x >> "name")) == toLower _label }) exitWith { _as = "town"; _p = getArray (_x >> "position") } }
				forEach ("true" configClasses (configFile >> "CfgWorlds" >> worldName >> "Names"));
		};
	};
	_p = [_p select 0, _p select 1, 0]; private _moved = 0;
	if (_snap > 0 && { _as != "" }) then {
		private _best = [1e9, _p];
		{
			private _near = _p nearRoads _x;
			{
				private _i = getRoadInfo _x; private _a = +(_i select 6); private _b = +(_i select 7); _a set [2, 0]; _b set [2, 0]; private _d = _b vectorDiff _a;
				private _q = _a vectorAdd (_d vectorMultiply ((((_p vectorDiff _a) vectorDotProduct _d) / ((_d vectorDotProduct _d) max 0.01)) max 0 min 1));
				if (_p distance2D _q < _best select 0) then { _best = [_p distance2D _q, _q] };
			} forEach _near;
			if (_best select 0 < _x) exitWith {};
		} forEach [40, 100, 300, 1000];
		_moved = [-1, _best select 0] select (_best select 0 < 1e8); if (_moved >= 0) then { _p = _best select 1 };
	};
	["place", [_label, _as, [[_p select 0, _p select 1], 10] call _round, [_moved, 10] call _round]] call CHRT_out;
} forEach _places;
"ok"
