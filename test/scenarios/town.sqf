// A town as when a player comes near. Campaign must be running. _args: [[town, ...], seconds, global list for an addon's own spawner or ""]
// Antistasi (fn_distance.sqf) looks for real players only when it spawns civilians, and a stand-in never counts as one.
// So this test takes the same steps itself: the town's "_civ" state, its time limit, and the calls to the spawners; the rest is Antistasi's own code.
// One row per town: [town, its data, destroyed, frames/s before, samples [[s, civilians on foot, armed, civilian vehicles, others by side, frames/s], ...], left after 60 s, limits]
if (isNil "serverInitDone") exitWith { ["nocampaign", true] call CHRT_out; "ok" };
_args params ["_towns", "_seconds", "_list"];
private _unknown = _towns select { !(_x in citiesX) }; if (_unknown isNotEqualTo []) exitWith { ["unknown", _unknown] call CHRT_out; "ok" };
{
	private _town = _x; private _c = getMarkerPos _town; private _r = 600;
	private _there = { ((allUnits + vehicles) inAreaArray [_c, _r, _r]) select { alive _x && { _x isKindOf "AllVehicles" } && { !(_x isKindOf "Animal") } } };
	private _before = call _there; private _fps = 0; for "_i" from 1 to 5 do { sleep 2; _fps = _fps + diag_fps / 5 };
	private _u = [[_c select 0, _c select 1]] call _standin; _u setCaptive true; _u disableAI "MOVE"; _before pushBack _u;
	if (_list != "") then { (missionNamespace getVariable [_list, []]) pushBack _u };
	private _key = _town + "_civ"; private _busy = (spawner getVariable [_key, 2]) == 0;
	spawner setVariable [_key, 0, true]; spawner setVariable [_key + "_time", time + _seconds, false];
	if (!_busy && { !(_town in destroyedSites) }) then {
		{ [[_town], _x] call A3A_fnc_scheduler } forEach ["A3A_fnc_createAmbientCiv", "A3A_fnc_createAmbientCivTraffic", "SCRT_fnc_rivals_trySpawnWanderingGroup"] };
	private _samples = []; private _t0 = time;
	while { time - _t0 < _seconds } do {
		sleep 5;
		private _new = (call _there) - _before; private _men = _new select { _x isKindOf "CAManBase" }; private _civ = _men select { side group _x == civilian };
		_samples pushBack [round (time - _t0), { vehicle _x == _x } count _civ, { weapons _x isNotEqualTo [] } count _civ,
			{ !(_x isKindOf "CAManBase") && { getNumber (configOf _x >> "side") == 3 } } count _new,
			[west, east, resistance] apply { private _s = _x; { side group _x == _s } count _men }, [diag_fps, 10] call _round];
	};
	if (_list != "") then { private _l = missionNamespace getVariable [_list, []]; _l deleteAt (_l find _u) };
	[_u] call _remove; spawner setVariable [_key + "_time", 0, false]; sleep 60;
	private _left = ((call _there) - _before) apply { [typeOf _x, [getPosATL _x, 1] call _round, str side group _x] };
	["town", [_town, A3A_townData getOrDefault [_town, []], _town in destroyedSites, [_fps, 10] call _round, _samples, _left,
		["globalCivilianMax", "civTraffic", "civPerc"] apply { [_x, missionNamespace getVariable [_x, "not set"]] }]] call CHRT_out;
} forEach _towns;
"ok"
