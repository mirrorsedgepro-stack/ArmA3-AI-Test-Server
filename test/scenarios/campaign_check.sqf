// After the load: is the campaign what the save says? _args: [seconds to wait for the load, headless clients expected]
private _end = diag_tickTime + (_args select 0);
waitUntil { sleep 5; (!isNil "serverInitDone" && { serverInitDone }) || diag_tickTime > _end };
if (isNil "serverInitDone" || { !serverInitDone }) exitWith { ["campaign", "not loaded"] call CHRT_out; "ok" };
// headless clients start after the server and take a few minutes to join
private _hcs = { count ((entities "HeadlessClient_F") select { owner _x > 2 }) };
waitUntil { sleep 5; call _hcs >= (_args select 1) || diag_tickTime > _end };
private _settled = false;
private _until = diag_tickTime + 180;
waitUntil {
    private _before = count allUnits;
    sleep 20;
    _settled = abs ((count allUnits) - _before) < (0.05 * (_before max 1));
    _settled || {diag_tickTime >= _until}
};
private _initial = count allUnits;
private _samples = [];
private _sum = 0;
for "_i" from 1 to 30 do {
    sleep 2;
    private _fps = diag_fps;
    _samples pushBack _fps;
    _sum = _sum + _fps;
};
["frames", [_sum / 30, selectMin _samples, _initial, count allUnits, _settled]] call CHRT_out;
private _stat = { private _v = [_this] call A3A_fnc_returnSavedStat; if (isNil "_v") then { [] } else { _v } };
private _gov = "prestigeOPFOR" call _stat; private _reb = "prestigeBLUFOR" call _stat; private _gar = "garrison" call _stat;
// The save contains two positional arrays. Python matches their old order against a clean run.
["towns", citiesX apply { [_x, (A3A_townData get _x) select [2, 2]] }] call CHRT_out;
["support", [_gov, _reb]] call CHRT_out;
private _known = _gar apply { _x select 0 };
// by kind: Antistasi sets roadblocks of its own at random roads on every load (control_*), so the total drifts
private _kinds = [["airports", "airportsX"], ["military bases", "milbases"], ["resources", "resourcesX"], ["factories", "factories"], ["outposts", "outposts"], ["seaports", "seaports"], ["towns", "citiesX"], ["controls", "controlsX"]]
	apply { [_x select 0, missionNamespace getVariable [_x select 1, []]] };
private _rest = +markersX; { _rest = _rest - (_x select 1) } forEach _kinds;
["kinds", (_kinds apply { [_x select 0, count (_x select 1)] }) + [["others", count _rest]]] call CHRT_out;
["campaign", [count markersX, markersX - _known - controlsX, server getVariable ["resourcesFIA", -1], "resourcesFIA" call _stat,
	call _hcs, count allUnits, count vehicles]] call CHRT_out;
"ok"
