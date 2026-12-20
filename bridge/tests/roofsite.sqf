// The outposts on roofs (fn_roofsite.sqf): test/bed.py run bridge/tests/roofsite.sqf 200
// At every site a stand-in rebel is set down the way fast travel does it (terrain height, 10 m from the marker): he must
// end on the roof, or stay where he is at a site in the street; the flag and the men Antistasi makes there must be up too, and alive and not fallen 45 s later.
// A soldier who walks in the sewer under the first site must be left there. Prints step|[name, pass, text]; the value is PASS or FAIL.
if (isNil "serverInitDone") exitWith { ["step", ["campaign", false, "no campaign: run scenario campaign first"]] call CHRT_out; "FAIL" };
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false } };
private _h = { (getPosASL _this) select 2 };
private _g = createGroup [teamPlayer, true];
private _man = { private _u = _g createUnit ["I_Soldier_F", _this, [], 0, "NONE"]; _u allowDamage false; _u setCaptive true; _u disableAI "MOVE"; _u };
private _all = A3GM_roofsites select { markerPos (_x select 0) distance2D (_x select 1) < 30 };
["sites", _all isNotEqualTo [], format ["%1 of %2 markers in place: %3", count _all, count A3GM_roofsites, _all apply { [_x select 0, sidesX getVariable [_x select 0, sideUnknown], count (garrison getVariable [_x select 0, []])] }]] call _step;
private _first = (_all select 0) select 1;
private _walker = [0, 0, 0] call _man;
_walker setPosATL ((markerPos (_all select 0 select 0) getPos [10, 200]) findEmptyPosition [1, 50, "I_Soldier_F"]);   // first seen down there, like one who walked in
private _us = _all apply { [2400, 11000 + 5 * (_all find _x), 0] call _man };
sleep 2.5;
{ _x setPosATL ((markerPos (_all select _forEachIndex select 0) getPos [10, 200]) findEmptyPosition [1, 50, typeOf _x]) } forEach _us;
private _below = _us apply { round (_x call _h) };
sleep 3;
{
    _x params ["_site", "_at"]; private _u = _us select _forEachIndex;
    ["fast travel " + _site, abs ((_u call _h) - (_at select 2)) < 1 && {_u distance2D _at < ([60, 4] select (_below select _forEachIndex < (_at select 2) - 5))}, format ["set down at %1 m, 3 s later at %2 m (roof %3 m), %4 m from the spot", _below select _forEachIndex, round (_u call _h), _at select 2, round (_u distance2D _at)]] call _step;
    _u setVariable ["spawner", true, true];
} forEach _all;
// a rebel site's men appear for real players and enemies only, so ask for them the way Antistasi's own missions do
private _force = (_all apply { _x select 0 }) - forcedSpawn;
forcedSpawn append _force;
sleep 70;
["sewer walker stays", (_walker call _h) < (_first select 2) - 20, format ["at %1 m", round (_walker call _h)]] call _step;
private _men = { private _s = _this; allUnits select { alive _x && {(_x getVariable ["markerX", ""]) == _s} } };
private _had = _all apply { (_x select 0) call _men };
sleep 45;
{
    _x params ["_site", "_at", "_f", "_posts", "_yard"]; private _m = _had select _forEachIndex; private _floor = if (_yard isEqualTo []) then { (selectMin (_posts apply { _x select 2 })) - 1.5 } else { (_yard select 4) - 1.5 };
    private _flags = nearestObjects [_at select [0, 2], ["FlagCarrier"], 60, true];
    ["flag " + _site, _flags isNotEqualTo [] && {_flags findIf { abs ((_x call _h) - (_f select 2)) > 4 } < 0}, str (_flags apply { [typeOf _x, round (_x call _h)] })] call _step;
    ["men " + _site, _m isNotEqualTo [] && {{ !alive _x || {(_x call _h) < _floor} } count _m == 0}, format ["of %1 after 45 s: %2 dead, %3 hurt, %4 at a post, %5 below the site (under %6 m), heights %7", count _m, { !alive _x } count _m,
        { damage _x > 0.1 } count _m, { private _u = _x; _posts findIf { (getPosASL _u) distance _x < 1.5 } >= 0 } count _m, { (_x call _h) < _floor } count _m, round _floor, (_m apply { round (_x call _h) }) call { private _o = []; { _o pushBackUnique _x } forEach _this; _o sort true; _o }]] call _step;
} forEach _all;
forcedSpawn = forcedSpawn - _force;
{ deleteVehicle _x } forEach (_us + [_walker]);
["FAIL", "PASS"] select _ok
