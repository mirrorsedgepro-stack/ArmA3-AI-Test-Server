// Scripted test of the night helicopter (issue #32 of the map repo), zombie kind, on the test server:
//   test/bed.py up live --bridge a3gm.pbo; test/bed.py scenario campaign; test/bed.py run bridge/tests/zheli.sqf 900
// A stand-in AI rebel stands where a player would; daylight, then a jump to night, so the bridge's own nightfall
// roll fires (chance and zombie share forced to 1, arrival 15 to 30 s after nightfall at x4). Each step prints
//   step|["<name>", true|false, "<what was seen>"]
// and the helicopter every 2 s as trace|[s, metres from the stand-in, height, speed, on the ground, zombies aboard,
// zombies got out]. The script's value is PASS or FAIL. The bridge's own lines: docker logs chrtest | grep 'A3GM|zheli'
if (isNil "serverInitDone") exitWith { ["step", ["campaign", false, "no campaign: run scenario campaign first"]] call CHRT_out; "FAIL" };
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false }; _pass };

// the stand-in: on open ground 1.2 to 2.2 km from the rebel HQ, where a player might be
private _hq = markerPos "Synd_HQ";
private _pos = [_hq, 1200, 2200, 5, 0, 0.25, 0] call BIS_fnc_findSafePos;
private _u = (createGroup [teamPlayer, true]) createUnit [typeOf petros, _pos, [], 0, "NONE"];
_u allowDamage false; _u setVariable ["spawner", true, true];
["standin", true, format ["at grid %1, %2 m from the HQ", mapGridPosition _u, round (_u distance2D _hq)]] call _step;

// force the roll; keep the boss away (it blocks the helicopter); put the settings back at the end
private _keepNs = [A3GM_ns_heli_0, A3GM_ns_heli_1, A3GM_ns_helizombie_0, A3GM_ns_helizombie_1];
private _keep = [A3GM_zheli_on, 0, 0, A3GM_zheli_window, missionNamespace getVariable ["A3GM_boss_chance", 0]];
A3GM_zheli_on = true; A3GM_ns_heli_0 = 1; A3GM_ns_helizombie_0 = 1; A3GM_ns_heli_1 = 1; A3GM_ns_helizombie_1 = 1; A3GM_zheli_window = [60, 60];
A3GM_boss_chance = 0;
setDate [date select 0, date select 1, date select 2, 12, 0];
sleep 40;   // the bridge looks every 30 s: it must see daylight first
A3GM_night_standins pushBack _u;
private _helis0 = vehicles select { _x isKindOf "Helicopter" };
private _z0 = allUnits select { typeOf _x in A3GM_night_zclasses };
setDate [date select 0, date select 1, date select 2, 23, 0];
sleep 3;
["night", sunOrMoon < 0.5, format ["skipped to %1:%2, sunOrMoon %3, time x%4", date select 3, date select 4, sunOrMoon, timeMultiplier]] call _step;

private _t = time;
waitUntil { sleep 1; A3GM_zheli_busy || {time - _t > 120} };
["fired", A3GM_zheli_busy, format ["the nightfall roll started the event %1 s after the jump to night", round (time - _t)]] call _step;

private _heli = objNull;
waitUntil {
    sleep 1;
    private _n = (vehicles select { _x isKindOf "Helicopter" && {alive _x} }) - _helis0;
    if (_n isNotEqualTo []) then { _heli = _n select 0 };
    !isNull _heli || {time - _t > 150}
};
if !(["spawned", !isNull _heli, if (isNull _heli) then { "no helicopter" } else {
        format ["%1, %2 m from the stand-in, %3 m up", typeOf _heli, round (_heli distance2D _u), round ((getPosATL _heli) select 2)] }] call _step) exitWith {
    A3GM_night_standins = A3GM_night_standins - [_u]; deleteVehicle _u; "FAIL"
};
sleep 2;
// the mod's zombies cannot sit in a vehicle: the bridge fixes them in the cabin (attachTo) until the door
private _aboard = (attachedObjects _heli) select { typeOf _x in A3GM_night_zclasses };
private _inside = _aboard select { (_heli worldToModel (ASLToAGL getPosASL _x)) params ["_mx", "_my", "_mz"]; abs _mx < 3 && {abs _my < 8} && {abs _mz < 3} };
["aboard", _aboard isNotEqualTo [] && {count _inside == count _aboard}, format ["%1 zombies carried in the cabin, %2 of them inside the helicopter's body", count _aboard, count _inside]] call _step;

// follow it until it has landed and the zombies are out (or 6 minutes)
private _landedAt = -1; private _landPos = [];
private _outUnits = []; private _rows = [];   // zombies out, and for each [s, metres from the helicopter, helicopter height] when first seen out
private _t1 = time;
waitUntil {
    sleep 2;
    private _alt = (getPosATL _heli) select 2;
    private _down = alive _heli && {isTouchingGround _heli || {_alt < 1.5}} && {speed _heli < 3};
    if (_down && {_landedAt < 0} && {_heli distance2D _u < 600}) then { _landedAt = round (time - _t1); _landPos = getPosATL _heli };
    {
        if (alive _x && {isNull attachedTo _x} && {!(_x in _outUnits)}) then { _outUnits pushBack _x; _rows pushBack [round (time - _t1), round (_x distance2D _heli), round _alt] };
    } forEach _aboard;
    ["trace", [round (time - _t1), round (_heli distance2D _u), round _alt, round speed _heli, _down,
        { attachedTo _x == _heli } count _aboard, count _outUnits]] call CHRT_out;
    !alive _heli || {count _outUnits == count _aboard && {_landedAt >= 0}} || {time - _t1 > 360}
};
["landed", _landedAt >= 0, if (_landedAt < 0) then { format ["not down near the stand-in; %1, %2 m away, %3 m up", ["destroyed", "alive"] select alive _heli,
    round (_heli distance2D _u), round ((getPosATL _heli) select 2)] } else {
    format ["on the ground %1 s after it spawned, %2 m from the stand-in", _landedAt, round (_landPos distance2D _u)] }] call _step;
private _near = _rows select { (_x select 1) <= 25 && {(_x select 2) < 2} };
["got out", _aboard isNotEqualTo [] && {count _near == count _aboard},
    format ["%1 of %2 zombies left the helicopter, %3 of them within 25 m of it while it was on the ground; first at %4 s, last at %5 s",
        count _rows, count _aboard, count _near, selectMin ((_rows apply { _x select 0 }) + [999]), selectMax ((_rows apply { _x select 0 }) + [0])]] call _step;
// zombies that were never aboard, standing near where it landed: the old "out of nowhere"
private _strays = if (_landPos isEqualTo []) then { [] } else {
    allUnits select { alive _x && {typeOf _x in A3GM_night_zclasses} && {!(_x in _aboard)} && {!(_x in _z0)} && {_x distance2D _landPos < 80} } };
["none from nowhere", _strays isEqualTo [], format ["%1 other zombies within 80 m of the landing place", count _strays]] call _step;

// it should lift off again and go
sleep 20;
["left", !alive _heli || {((getPosATL _heli) select 2) > 10} || {isNull _heli},
    if (isNull _heli || {!alive _heli}) then { "gone" } else { format ["%1 m up, %2 m from the stand-in", round ((getPosATL _heli) select 2), round (_heli distance2D _u)] }] call _step;

A3GM_night_standins = A3GM_night_standins - [_u]; deleteVehicle _u;
A3GM_zheli_on = _keep select 0; _keepNs params ["_kh0", "_kh1", "_kz0", "_kz1"]; A3GM_ns_heli_0 = _kh0; A3GM_ns_heli_1 = _kh1; A3GM_ns_helizombie_0 = _kz0; A3GM_ns_helizombie_1 = _kz1; A3GM_zheli_window = _keep select 3;
A3GM_boss_chance = _keep select 4;
["PASS", "FAIL"] select !_ok
