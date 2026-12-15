// After the load: is the campaign what the save says? _args: [seconds to wait for the load, headless clients expected]
private _end = diag_tickTime + (_args select 0);
waitUntil { sleep 5; (!isNil "serverInitDone" && { serverInitDone }) || diag_tickTime > _end };
if (isNil "serverInitDone") exitWith { ["campaign", "not loaded"] call CHRT_out; "ok" };
// headless clients start after the server and take a few minutes to join
private _hcs = { count ((entities "HeadlessClient_F") select { owner _x > 2 }) };
waitUntil { sleep 5; call _hcs >= (_args select 1) || diag_tickTime > _end };
sleep 20;
private _stat = { private _v = [_this] call A3A_fnc_returnSavedStat; if (isNil "_v") then { [] } else { _v } };
private _gov = "prestigeOPFOR" call _stat; private _reb = "prestigeBLUFOR" call _stat; private _gar = "garrison" call _stat;
// Garrison preserves marker order, including the original citiesX subsequence.
private _known = _gar apply { _x select 0 };
private _saved = _known select { _x in citiesX };
private _bad = [];
if (count _saved != count _gov || { count _reb != count _gov }) then {
    _bad pushBack "saved town list mismatch";
} else {
    {
        private _d = A3A_townData get _x;
        if ((_d select 2) != (_gov select _forEachIndex) || { (_d select 3) != (_reb select _forEachIndex) }) then { _bad pushBack _x };
    } forEach _saved;
};
["campaign_towns", citiesX - _saved] call CHRT_out;
["campaign", [count citiesX, count _gov, _bad, count markersX, markersX - _known - controlsX, server getVariable ["resourcesFIA", -1], "resourcesFIA" call _stat,
	call _hcs, round diag_fps, count allUnits, count vehicles]] call CHRT_out;
"ok"
