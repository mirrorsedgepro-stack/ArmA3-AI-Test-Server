// Numbers sent as text reach the actions (issue: typed commands fell back to defaults): test/bed.py run bridge/tests/textnumbers.sqf 60
// Every call is refused before it fires anything, or only changes the weather. Prints step|[name, pass, text]; the value is PASS or FAIL.
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false } };
private _r = ["0.8", "0.5", "0.1"] call A3GM_fnc_weather;
["weather text", _r select 0 && {abs (overcastForecast - 0.8) < 0.02 || {abs (overcast - 0.8) < 0.02}}, format ["%1, overcast %2 going to %3", _r, overcast, overcastForecast]] call _step;
{
    _x params ["_name", "_fnc", "_args"];
    private _r = _args call _fnc;
    [_name + " refuses a word", !(_r select 0) && {"number" in (_r select 1)}, str _r] call _step;
} forEach [["weather", A3GM_fnc_weather, ["lots"]], ["firemission", A3GM_fnc_fireMission, ["065123", "many"]],
    ["mortar", A3GM_fnc_mortar, ["", "many"]], ["qrf", A3GM_fnc_qrf, ["", "big"]]];
// past the number check: these fail for another reason (no player, bad grid), not for the number
{
    _x params ["_name", "_fnc", "_args"];
    private _r = _args call _fnc;
    [_name + " takes text", !("number" in (_r select 1)), str _r] call _step;
} forEach [["firemission", A3GM_fnc_fireMission, ["1", "3"]], ["mortar", A3GM_fnc_mortar, ["nobody", "2"]], ["qrf", A3GM_fnc_qrf, ["nobody", "4"]]];
["FAIL", "PASS"] select _ok
