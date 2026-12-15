// One tracked AI drive. _args: [from [x, y], to [x, y], vehicle class, time limit s, hand to a headless client, start facing away, behaviour, led by a passenger]
_args params ["_from", "_to", "_class", "_limit", "_hc", ["_away", false], ["_mode", "AWARE"], ["_lead", false]];
private _road = { private _r = [[_this select 0, _this select 1, 0], 60] call BIS_fnc_nearestRoad; if (isNull _r) then { [_this select 0, _this select 1, 0] } else { getPosATL _r } };
private _a = _from call _road; private _b = _to call _road;
private _hcs = { (entities "HeadlessClient_F") select { owner _x > 2 } };
if (_hc) then { private _end = diag_tickTime + 300; waitUntil { sleep 2; count (call _hcs) > 0 || diag_tickTime > _end } };   // it joins minutes after the start
private _v = createVehicle [_class, _a, [], 0, "NONE"];
// Facing along the road, the way that leads towards the goal (a parked vehicle stands like that); facing away: it has to
// turn round first (dead ends). Then set down level just above the ground: a vehicle left exactly as created on a road
// point sometimes never plans a route (seen with one car and one truck at three road points, every time).
private _rd = [_a, 20] call BIS_fnc_nearestRoad; private _ri = getRoadInfo _rd; private _next = roadsConnectedTo [_rd, true];
private _dir = if (count _ri > 7) then { (_ri select 6) getDir (_ri select 7) } else { _a getDir _b };
if (abs ((((_dir - (_a getDir _b)) + 540) % 360) - 180) > 90) then { _dir = _dir + 180 };
if (count _next == 1) then { _dir = _a getDir (_next select 0) };      // a dead end: the only way on
_v setDir (_dir + ([0, 180] select _away));
_v setVectorUp surfaceNormal _a; _v setPosATL [_a select 0, _a select 1, 0.3];
private _g = createVehicleCrew _v;
_g setBehaviourStrong _mode;      // CARELESS keeps to roads best; a squad driver is AWARE, and COMBAT once it knows of enemies
 _g setSpeedMode "NORMAL";
if (_lead) then {
	// as when a player rides in the back and orders the driver: a leader in a cargo seat, a move order, no waypoint
	private _l = _g createUnit [typeOf driver _v, _a, [], 0, "NONE"]; _l moveInCargo _v; _g selectLeader _l;
	(driver _v) commandMove _b;
} else {
	private _wp = _g addWaypoint [_b, 0]; _wp setWaypointType "MOVE"; _wp setWaypointCompletionRadius 15;
};
private _where = "server";
if (_hc) then {
	// a vehicle driven on a headless client is simulated there, like a garrison's on the live server
	private _h = call _hcs;
	if (count _h > 0) then { _g setGroupOwner (owner (_h select 0)); _where = "headless client" } else { _where = "server (no headless client connected)" };
};
private _t0 = time; private _log = []; private _best = _v distance2D _b; private _len = _best; private _slow = 0; private _why = "";
waitUntil {
	sleep 1;
	private _p = getPosATL _v;
	_log pushBack [round (time - _t0), round (_p select 0), round (_p select 1), round ((_p select 2) * 10) / 10, round (speed _v), isOnRoad _p || { count (_p nearRoads 20) > 0 }, round (damage _v * 100) / 100];      // on or within 20 m of a road
	_best = _best min (_v distance2D _b);
	_slow = if (abs (speed _v) < 2) then { _slow + 1 } else { 0 };
	_why = call {
		if (_v distance2D _b < 25) exitWith { "arrived" };
		if (!alive _v) exitWith { "destroyed" };
		if (isNull driver _v || { !alive driver _v }) exitWith { "the driver got out or died" };
		if (!canMove _v) exitWith { "disabled" };
		if (surfaceIsWater _p && { (getPosASL _v) select 2 < -1 }) exitWith { "in water" };
		if (_slow > 45) exitWith { "stood still for 45 s" };
		if (time - _t0 > _limit) exitWith { "time limit" };
		""
	};
	_why != ""
};
["drive", [_why, round (time - _t0), round _len, round _best, (getPosATL _v) apply { round _x }, _where, _a apply { round _x }, _b apply { round _x }, if (isNull driver _v) then { "" } else { (expectedDestination driver _v) select 1 }, if (isNull driver _v) then { "" } else { behaviour driver _v }]] call CHRT_out;
["trace", _log] call CHRT_out;
if (_why != "arrived") then {
	// what it stopped against, and what broke
	["near", ((nearestObjects [_v, [], 15]) - [_v] - (crew _v)) apply { [typeOf _x, (getModelInfo _x) select 0, round (_x distance _v), (getPosATL _x) apply { round _x }] }] call CHRT_out;
	private _h = getAllHitPointsDamage _v;
	if (count _h > 2) then { ["hit", ((_h select 0) select { (_h select 2) select ((_h select 0) find _x) > 0 })] call CHRT_out };
};
{ deleteVehicle _x } forEach (crew _v); deleteVehicle _v; deleteGroup _g; "ok"
