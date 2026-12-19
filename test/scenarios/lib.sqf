// Put in front of every packaged test by test/bed.py. Heights are metres above sea level unless a name says otherwise.
private _round = { params ["_v", ["_n", 100]]; if (_v isEqualType []) then { _v apply { (round (_x * _n)) / _n } } else { (round (_v * _n)) / _n } };
private _name = { if (isNull _this) exitWith { "ground" }; private _t = typeOf _this; if (_t == "") then { (getModelInfo _this) select 0 } else { _t } };
// The server loads a map object's shape only when something asks for it: rays go through one that nobody has touched. Call this before casting any.
private _load = { params ["_p", "_r"]; nearestTerrainObjects [[_p select 0, _p select 1], [], _r, false, true]; };
// the surface below a point: [its height, the object it belongs to (objNull: the ground)]; [-9999, objNull] with nothing within _deep metres
private _under = {
	params ["_p", ["_skip", objNull], ["_deep", 100]];
	private _best = [-9999, objNull];      // both shapes: some roofs have no walking surface, and the ray would go on to the ground
	{
		private _h = lineIntersectsSurfaces [_p vectorAdd [0, 0, 0.6], _p vectorAdd [0, 0, -_deep], _skip, objNull, true, 1, _x, "NONE"];
		if (_h isNotEqualTo [] && { ((_h select 0) select 0) select 2 > (_best select 0) }) then { _best = [((_h select 0) select 0) select 2, (_h select 0) select 2] };
	} forEach ["ROADWAY", "GEOM"];
	_best
};
// what is above a standing person's head: [metres above the feet, object]; [99, objNull] with nothing within _high metres
private _over = {
	params ["_p", ["_skip", objNull], ["_high", 20]];
	private _h = lineIntersectsSurfaces [_p vectorAdd [0, 0, 1.7], _p vectorAdd [0, 0, _high], _skip, objNull, true, 1, "GEOM", "VIEW"];
	if (_h isEqualTo []) then { [99, objNull] } else { [(((_h select 0) select 0) select 2) - (_p select 2), (_h select 0) select 2] }
};
// [x, y] or [x, y, height] -> [x, y, height], on the ground (or the water) when no height is given
private _asl = { if (count _this > 2) then { _this } else { [_this select 0, _this select 1, (getTerrainHeightASL _this) max 0] } };
private _inSea = { surfaceIsWater _this && { (_this select 2) < 0.3 } };
// Antistasi wakes a site for a rebel with "spawner" set, as it does for a player. Civilians need a real player: see town.sqf.
private _standin = {
	params ["_p", ["_side", sideUnknown]];
	if (_side == sideUnknown) then { _side = missionNamespace getVariable ["teamPlayer", resistance] };
	private _class = if (!isNil "petros" && { _side == side group petros }) then { typeOf petros } else {
		["B_Soldier_F", "O_Soldier_F", "I_Soldier_F", "C_man_1"] select (([west, east, resistance] find _side) max 0) };
	if (_side == civilian) then { _class = "C_man_1" };
	private _u = (createGroup [_side, true]) createUnit [_class, [_p select 0, _p select 1, 0], [], 0, "NONE"];
	if (count _p > 2) then { _u setPosASL _p };
	_u allowDamage false; _u setVariable ["spawner", true, true]; _u
};
private _remove = { { private _g = group _x; deleteVehicle _x; if (!isNull _g && { units _g isEqualTo [] }) then { deleteGroup _g } } forEach _this };
private _send = { params ["_tag", "_rows", ["_n", 30]]; for "_i" from 0 to (count _rows) - 1 step _n do { [_tag, _rows select [_i, _n]] call CHRT_out } };
