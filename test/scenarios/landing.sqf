// Where Antistasi's fast travel puts a player at a site: fn_fastTravelRadio goes 10 m from the marker in a random direction,
// asks for an empty place within 50 m and sets him on the TERRAIN (setPosATL). _args: [marker, ...] ([] = every site, no roadblocks)
// One row per site: [marker, landings under a floor, landings, deepest, an example [x, y]]
private _sites = if (_args isEqualTo []) then { markersX select { !("control" in _x) } } else { _args };
{
	private _c = markerPos _x; private _n = 0; private _bad = 0; private _deep = 0; private _eg = [];
	[_c, 80] call _load;
	for "_a" from 0 to 330 step 30 do {
		private _p = (_c getPos [10, _a]) findEmptyPosition [1, 50, "I_G_Soldier_F"];
		if (_p isNotEqualTo []) then {
			_n = _n + 1;
			private _g = getTerrainHeightASL _p;
			private _ring = [0, 45, 90, 135, 180, 225, 270, 315] apply { getTerrainHeightASL (_p getPos [120, _x]) };
			_ring sort true;
			private _roof = lineIntersectsSurfaces [[_p select 0, _p select 1, _g + 150], [_p select 0, _p select 1, _g + 3], objNull, objNull, true, 1, "GEOM", "NONE"];
			// dug out: well under the ground around it, with something over it. A house on level ground is neither.
			if (((_ring select 3) + (_ring select 4)) / 2 - _g > 8 && { _roof isNotEqualTo [] }) then {
				_bad = _bad + 1; _eg = [[_p select 0, _p select 1]] call _round;
				_deep = _deep max ((((_roof select 0) select 0) select 2) - _g);
			};
		};
	};
	["landing", [_x, _bad, _n, [_deep] call _round, _eg]] call CHRT_out;
} forEach _sites;
"ok"
