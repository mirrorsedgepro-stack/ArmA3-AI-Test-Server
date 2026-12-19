// A stand-in rebel beside each site, so Antistasi spawns its garrison. Campaign must be running.
// _args: [[marker, ...], [[x, y], ...] one stand-in for each marker, one for all, or none (a ring of 100 m, on land), floor height or false]
// One row per site: [marker, side, garrison list, its own soldiers, vehicles, flags, in the air, under the ground, position,
//   [soldiers of that side within 250 m, stand-in, soldiers in water, flag/vehicle/weapon in water, what men over 3 m stand on, [[where, metres off, above terrain, underfoot, overhead], ...]]]
if (isNil "serverInitDone") exitWith { ["nocampaign", true] call CHRT_out; "ok" };
_args params ["_markers", "_from", "_floor"];
private _unknown = _markers select { !(_x in markersX) }; if (_unknown isNotEqualTo []) exitWith { ["unknown", _unknown] call CHRT_out; "ok" };
private _ring = {
	private _c = _this; private _spot = []; [_c, 450] call _load;
	{
		private _r = _x;
		for "_d" from 60 to 390 step 30 do {
			private _p = _c getPos [_r, _d]; private _q = [_p select 0, _p select 1, getTerrainHeightASL _p];
			// on land, with nothing under or over it but the ground
			if (_spot isEqualTo [] && { !surfaceIsWater _p } && { isNull ((([_q vectorAdd [0, 0, 30], objNull, 60]) call _under) select 1) }) then { _spot = [_p select 0, _p select 1] };
		};
		if (_spot isNotEqualTo []) exitWith {};
	} forEach [100, 60, 150, 250, 400];
	if (_spot isEqualTo []) then { [(_c select 0) + 90, (_c select 1) + 40] } else { _spot }
};
private _spots = _markers apply { (getMarkerPos _x) call _ring };
if (count _from == count _markers) then { _spots = _from } else { if (_from isNotEqualTo []) then { _spots = _markers apply { _from select 0 } } };
private _men = (_spots arrayIntersect _spots) apply { [_x] call _standin };
sleep 80;
// Antistasi writes the marker's name on every man it spawns for it ("markerX"). A version that does not: the nearest marker.
private _tagged = allUnits findIf { (_x getVariable ["markerX", ""]) in markersX } >= 0;
private _of = { private _m = _x getVariable ["markerX", ""]; if (!_tagged) then { _m = [markersX, _x] call BIS_fnc_nearestPosition }; _m };
{
	private _m = _x; private _c = getMarkerPos _m; private _side = sidesX getVariable [_m, sideUnknown];
	private _all = (units _side) select { _x distance2D _c < 250 && { alive _x } && { !(_x in _men) } };
	private _own = (units _side) select { alive _x && { !(_x in _men) } && { _x distance2D _c < 600 } && { (call _of) == _m } };
	private _foot = _own select { vehicle _x == _x };
	private _gear = (vehicles select { _x distance2D _c < 150 && { !(_x isKindOf "WeaponHolder") } }); private _flags = nearestObjects [_c, ["FlagCarrier"], 150];
	private _air = []; private _below = []; private _sea = []; private _high = []; private _list = [];
	{
		private _p = getPosASL _x; private _g = (_p select 2) - getTerrainHeightASL _p; private _s = [_p, _x] call _under; private _o = [_p, _x] call _over; private _gap = (_p select 2) - (_s select 0);
		private _at = [getPosATL _x, 1] call _round;
		if (_gap > 3 && { !isTouchingGround _x }) then { _air pushBack _at };
		if (_g < -1) then { _below pushBack _at };
		if (_p call _inSea) then { _sea pushBack _at };
		if (_g > 3 && { _gap <= 3 }) then { _high pushBack ((_s select 1) call _name) };
		private _where = call {
			if (_floor isEqualType 0 && { !isNull (_o select 1) }) exitWith { if (abs ((_p select 2) - _floor) < 0.5) then { "inside" } else { if (_p select 2 < _floor) then { "under floor" } else { "under cover" } } };
			if (_g < -1) exitWith { "below terrain" };
			if (_gap > 3) exitWith { "in the air" };
			if (!isNull (_s select 1)) exitWith { "on object" };
			if (!isNull (_o select 1)) exitWith { "under cover" };
			"ground" };
		_list pushBack [_where, round (_x distance2D _c), [_g, 10] call _round, (_s select 1) call _name, if (isNull (_o select 1)) then { "" } else { (_o select 1) call _name }];
	} forEach _foot;
	["site", [_m, str _side, count (garrison getVariable [_m, []]), count _own, count _gear, count _flags, _air, _below, [_c, 1] call _round,
		[count _all, _spots select _forEachIndex, _sea, ((_gear + _flags) select { (getPosASL _x) call _inSea && { !(_x isKindOf "Ship") } }) apply { [typeOf _x, [getPosASL _x, 1] call _round] }, _high, _list]]] call CHRT_out;
} forEach _markers;
_men call _remove; "ok"
