// Average frame rate, one reading every 2 s. _args: [seconds, [x, y] or [], soldiers to add as a fixed load]
_args params ["_seconds", "_at", "_load"];
private _made = [];
if (_at isEqualTo [] ) then { _at = [worldSize / 2, worldSize / 2] } else { _made pushBack ([_at] call _standin) };
while { count _made < _load } do {
	private _g = createGroup [civilian, true];
	for "_i" from 1 to 8 do { _made pushBack (_g createUnit ["C_man_1", [(_at select 0) - 150 + random 300, (_at select 1) - 150 + random 300, 0], [], 5, "NONE"]) };
	_g setBehaviourStrong "AWARE";
	for "_i" from 1 to 4 do { (_g addWaypoint [_at + [0], 200]) setWaypointType (["MOVE", "CYCLE"] select (_i == 4)) };
};
sleep 15;
private _s = []; private _end = diag_tickTime + _seconds;
while { diag_tickTime < _end } do { sleep 2; _s pushBack diag_fps };
private _sum = 0; { _sum = _sum + _x } forEach _s;
["fps", [[_sum / count _s, 10] call _round, [selectMin _s, 10] call _round, count allUnits, count allMissionObjects "", count (allUsers select { (getUserInfo _x) select 7 })]] call CHRT_out;
_made call _remove;
"ok"
