// How Antistasi sees sites and places. Campaign must be running. _args: [[marker, ...], [[name, x, y], ...]]
if (isNil "serverInitDone") exitWith { ["nocampaign", true] call CHRT_out; "ok" };
private _lists = [["airport", "airportsX"], ["military base", "milbases"], ["resource", "resourcesX"], ["factory", "factories"], ["outpost", "outposts"], ["seaport", "seaports"], ["town", "citiesX"], ["control", "controlsX"]];
private _missing = ((_lists apply { _x select 1 }) + ["markersX", "sidesX", "garrison", "spawner", "distanceSPWN", "distanceSPWN1", "distanceSPWN2", "A3A_fnc_sizeMarker"]) select { isNil _x };
if (_missing isNotEqualTo []) exitWith { ["missing", _missing] call CHRT_out; "ok" };
_args params ["_markers", "_points"];
private _sites = airportsX + milbases + resourcesX + factories + outposts + seaports;
private _nearest = { params ["_list", "_p", "_n"]; private _d = (_list select { (getMarkerPos _x) distance2D _p < 20000 }) apply { [(getMarkerPos _x) distance2D _p, _x] }; _d sort true; (_d select [0, _n]) apply { _x select 1 } };
private _side = { str (sidesX getVariable [_this, sideUnknown]) };
["spawn", [distanceSPWN, distanceSPWN1, distanceSPWN2]] call CHRT_out;
private _real = _markers select { _x in markersX || { getMarkerPos _x isNotEqualTo [0, 0, 0] } };
{
	private _m = _x;
	if !(_m in _real) then { ["unknown", _m] call CHRT_out; continue };
	private _p = getMarkerPos _m;
	["marker", [_m, [_p, 1] call _round, markerSize _m, round markerDir _m, markerShape _m, round ([_m] call A3A_fnc_sizeMarker), (_lists select { _m in (missionNamespace getVariable (_x select 1)) }) apply { _x select 0 }, _m in markersX,
		_m call _side, count (garrison getVariable [_m, []]), count (spawner getVariable [_m + "_vehicle_places", []]), count (spawner getVariable [_m + "_flag_places", []]),
		([_sites - [_m], _p, 3] call _nearest) apply { [_x, round (_p distance2D getMarkerPos _x), _x call _side] }]] call CHRT_out;
} forEach _markers;
private _corners = {
	private _p = getMarkerPos _this; (markerSize _this) params ["_a", "_b"]; private _d = markerDir _this;
	[[_a, _b], [_a, -_b], [-_a, _b], [-_a, -_b]] apply { private _v = [_x + [0], -_d] call BIS_fnc_rotateVector2D; _p vectorAdd _v }
};
for "_i" from 0 to (count _real) - 2 do {
	for "_j" from _i + 1 to (count _real) - 1 do {
		private _a = _real select _i; private _b = _real select _j; private _d = (getMarkerPos _a) distance2D getMarkerPos _b;
		["pair", [_a, _b, round _d, (getMarkerPos _a) inArea _b, (getMarkerPos _b) inArea _a, { _x inArea _b } count (_a call _corners), { _x inArea _a } count (_b call _corners), _d < distanceSPWN]] call CHRT_out;
	};
};
{
	_x params ["_n", "_px", "_py"]; private _p = [_px, _py, 0];
	["point", [_n, [_px, _py], ([markersX, _p, 1] call _nearest) select 0, ([_sites, _p, 1] call _nearest) select 0, _real select { _p inArea _x }]] call CHRT_out;
} forEach _points;
"ok"
