// A stand-in player at a place. _args: [[x, y], seconds, side "" (rebels) | "west" | "east" | "independent" | "civilian", [x, y] to walk to or [], global list to join or ""]
// Every 15 s: ["at", [seconds, [[side, men, groups], ...] within 500 m, vehicles there, frames/s]]; then ["gone", is the stand-in gone]
_args params ["_at", "_seconds", "_side", "_to", "_list"];
private _u = [_at, switch (_side) do { case "west": { west }; case "east": { east }; case "independent": { resistance }; case "civilian": { civilian }; default { sideUnknown } }] call _standin;
_u setCaptive true; private _who = side group _u;
if (_list != "") then { (missionNamespace getVariable [_list, []]) pushBack _u };      // an addon that keeps its own list of players
if (_to isEqualTo []) then { _u disableAI "MOVE" } else { (group _u) setBehaviourStrong "CARELESS"; _u doMove (_to + [0]) };
private _t0 = time;
while { time - _t0 < _seconds } do {
	sleep 15;
	private _c = getPosATL _u; private _near = (allUnits inAreaArray [_c, 500, 500]) - [_u];
	["at", [round (time - _t0), [west, east, resistance, civilian] apply { private _s = _x; private _m = _near select { side group _x == _s }; [str _s, count _m, count (_m apply { group _x } arrayIntersect (_m apply { group _x }))] },
		{ _x distance2D _c < 500 && { !(_x isKindOf "WeaponHolder") } } count vehicles, [diag_fps, 10] call _round, [[_c select 0, _c select 1], 1] call _round]] call CHRT_out;
};
if (_list != "") then { private _l = missionNamespace getVariable [_list, []]; _l deleteAt (_l find _u) };
[_u] call _remove; sleep 1;
["gone", [isNull _u, str _who]] call CHRT_out;
"ok"
