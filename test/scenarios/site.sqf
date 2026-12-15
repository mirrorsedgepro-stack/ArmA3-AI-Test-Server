// A stand-in rebel walks up to each site, so Antistasi spawns its garrison. Campaign must be running.
// _args: [marker, ...]
if (isNil "serverInitDone") exitWith { ["nocampaign", true] call CHRT_out; "ok" };
private _men = [];
{
	private _c = getMarkerPos _x;
	private _u = (createGroup [teamPlayer, true]) createUnit [typeOf petros, _c vectorAdd [90, 40, 0], [], 0, "NONE"];
	_u allowDamage false; _u setVariable ["spawner", true, true];
	_men pushBack _u;
} forEach _args;
sleep 80;
{
	private _c = getMarkerPos _x;
	private _side = sidesX getVariable [_x, sideUnknown];
	private _near = allUnits select { _x distance2D _c < 250 && { side _x == _side } && { !(_x in _men) } };
	["site", [_x, str _side, count (garrison getVariable [_x, []]), count _near,
		count (vehicles select { _x distance2D _c < 150 && { !(_x isKindOf "WeaponHolder") } }),
		count (nearestObjects [_c, ["FlagCarrier"], 150]),
		(_near select { vehicle _x == _x && { !isTouchingGround _x } && { (getPosATL _x) select 2 > 3 } }) apply { (getPosATL _x) apply { round _x } },
		(_near select { (getPosATL _x) select 2 < -1 }) apply { (getPosATL _x) apply { round _x } },
		_c apply { round _x }]] call CHRT_out;
} forEach _args;
{ deleteVehicle _x } forEach _men; "ok"
