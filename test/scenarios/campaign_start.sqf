// Load the newest unfinished campaign of the save copy (live profile), as an admin would in the setup dialog.
if (!isNil "serverInitDone") exitWith { ["start", "already running"] call CHRT_out; "ok" };
private _sd = call A3A_fnc_collectSaveData;
private _i = _sd findIf { isNil { _x get "ended" } && { !isNil { _x get "factions" } } };
if (_i < 0) exitWith { ["start", format ["no campaign to load among %1 saves", count _sd]] call CHRT_out; "ok" };
private _d = _sd select _i;
_d set ["startType", "load"];
["start", "loading"] call CHRT_out;
[_d] call A3A_fnc_startGame;
"ok"
