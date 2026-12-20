// The outpost on the hospital roof (fn_roofsite.sqf): test/bed.py run bridge/tests/roofsite.sqf 200
// A stand-in rebel is set down at the site the way fast travel does it (terrain height, 10 m from the marker): he must
// end on the roof; the flag and the men Antistasi makes there must be on it too, alive a minute later, and not hurt
// by a fall. A soldier who walks in the sewer must be left there. Prints step|[name, pass, text]; the value is PASS or FAIL.
if (isNil "serverInitDone") exitWith { ["step", ["campaign", false, "no campaign: run scenario campaign first"]] call CHRT_out; "FAIL" };
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false } };
(A3GM_roofsites select 0) params ["_site", "_at"];
private _c = markerPos _site; private _z = _at select 2;
["marker", _c distance2D _at < 2, format ["%1 at %2", _site, _c]] call _step;
if (_c distance2D _at > 30) exitWith { "FAIL" };
private _h = { (getPosASL _this) select 2 };
private _g = createGroup [teamPlayer, true];
private _walker = _g createUnit ["I_Soldier_F", [0, 0, 0], [], 0, "NONE"];
_walker setPosATL [(_c select 0) + 25, (_c select 1) - 15, 0];   // first seen down there, like one who walked in
private _u = _g createUnit ["I_Soldier_F", [2400, 11000, 0], [], 0, "NONE"];
{ _x allowDamage false; _x setCaptive true; _x disableAI "MOVE" } forEach [_walker, _u];
sleep 2.5;
_u setPosATL ((_c getPos [10, 200]) findEmptyPosition [1, 50, typeOf _u]);
private _below = _u call _h;
sleep 2.5;
["fast travel", abs ((_u call _h) - _z) < 1, format ["set down at %1 m, 2.5 s later at %2 m (roof %3 m), %4 m from the spot", round _below, round (_u call _h), _z, round (_u distance2D _at)]] call _step;
_u setVariable ["spawner", true, true];
sleep 50;
["sewer walker stays", (_walker call _h) < _z - 20, format ["at %1 m", round (_walker call _h)]] call _step;
private _flags = nearestObjects [_at select [0, 2], ["FlagCarrier"], 60];
["flag", _flags isNotEqualTo [] && {_flags findIf { abs ((_x call _h) - _z) > 3 } < 0}, str (_flags apply { [typeOf _x, round (_x call _h)] })] call _step;
private _men = { allUnits select { alive _x && {(_x getVariable ["markerX", ""]) == _site} } };
private _before = call _men;
["men", _before isNotEqualTo [] && {{ (_x call _h) < 240 } count _before == 0}, format ["%1 men, heights %2", count _before, _before apply { round (_x call _h) }]] call _step;
sleep 45;
["men later", { !alive _x } count _before == 0 && {{ (_x call _h) < 240 } count _before == 0}, format ["of %1: %2 dead, %3 hurt, %4 on the roof, %5 in the street, %6 below", count _before, { !alive _x } count _before,
    { damage _x > 0.1 } count _before, { abs ((_x call _h) - _z) < 3 } count _before, { (_x call _h) > 240 && {(_x call _h) < _z - 3} } count _before, { (_x call _h) < 240 } count _before]] call _step;
{ deleteVehicle _x } forEach [_walker, _u];
["FAIL", "PASS"] select _ok
