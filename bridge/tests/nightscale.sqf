// Scripted test of night scaling (fn_nightscale.sqf) on the test server:
//   test/bed.py up live --bridge a3gm.pbo; test/bed.py scenario campaign; test/bed.py run bridge/tests/nightscale.sqf 900
// A stand-in AI rebel stands where a player would. The campaign is put on night 29, then daylight, then a jump to
// night: the bridge counts night 30 (level 1, every value at its .full value). Then: the darker-night floors, the
// night's supply crates (time sped up so they all come), a mission finished at night, an outbreak and the zombies
// a town gets, and dawn: crates gone, the bonus for a night survived. Each step prints
//   step|["<name>", true|false, "<what was seen>"]
// The script's value is PASS or FAIL. The bridge's own lines: docker logs chrtest 2>&1 | grep 'A3GM|ns'
if (isNil "serverInitDone") exitWith { ["step", ["campaign", false, "no campaign: run scenario campaign first"]] call CHRT_out; "FAIL" };
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false }; _pass };
private _money = { server getVariable ["resourcesFIA", 0] };

// the stand-in: open ground 1.2 to 2.2 km from the rebel HQ
private _hq = markerPos "Synd_HQ";
private _pos = [_hq, 1200, 2200, 5, 0, 0.25, 0] call BIS_fnc_findSafePos;
private _u = (createGroup [teamPlayer, true]) createUnit [typeOf petros, _pos, [], 0, "NONE"];
_u allowDamage false; _u setVariable ["spawner", true, true];
["standin", true, format ["at grid %1", mapGridPosition _u]] call _step;

// keep what the test changes; no helicopter or boss while it runs (they are tested elsewhere)
private _keep = [A3GM_ns_night, timeMultiplier, A3GM_zheli_on, missionNamespace getVariable ["A3GM_boss_chance", 0]];
A3GM_zheli_on = false; A3GM_boss_chance = 0;

// night 29 by day, then nightfall: the bridge counts night 30
[29] call A3GM_fnc_nightNo;
setDate [date select 0, date select 1, date select 2, 12, 0];
sleep 15;
A3GM_night_standins pushBack _u;
setTimeMultiplier 120;   // tonight's crates come within 2 game hours: 60 s at x120
A3GM_weather_hold = time + 600;   // no new weather phase during the test; a clearing sky under way must be lifted to the floors
600 setOvercast 0.1; 600 setFog 0;
private _before = [overcastForecast, fogForecast];
setDate [date select 0, date select 1, date select 2, 23, 0];
private _t0 = time;
waitUntil { sleep 1; A3GM_ns_dark || {time - _t0 > 30} };
["night counted", A3GM_ns_night == 30 && {A3GM_ns_level == 1}, format ["night %1, level %2", A3GM_ns_night, A3GM_ns_level toFixed 2]] call _step;

// every scaled value at its .full value
private _bad = A3GM_ns_curves select { abs (((_x select 0) call A3GM_ns_fnc_val) - (_x select 2)) > 0.001 };
["values at full", _bad isEqualTo [], format ["%1 of %2 off: %3; pertown %4, cap %5, heli %6, helizeds %7, crates %8",
    count _bad, count A3GM_ns_curves, _bad apply { _x select 0 }, "pertown" call A3GM_ns_fnc_val, "cap" call A3GM_ns_fnc_val,
    "heli" call A3GM_ns_fnc_val, "helizeds" call A3GM_ns_fnc_val, "crates" call A3GM_ns_fnc_val]] call _step;

// darker: overcast and fog head for at least the night's floors
(call A3GM_ns_fnc_floors) params ["_oc", "_fg"];
["darker", overcastForecast >= _oc - 0.01 && {fogForecast >= _fg - 0.01},
    format ["before nightfall heading to overcast %1, fog %2; now overcast %3 heading %4 (floor %5), fog %6 heading %7 (floor %8)",
    (_before select 0) toFixed 2, (_before select 1) toFixed 2, overcast toFixed 2, overcastForecast toFixed 2, _oc toFixed 2,
    fog toFixed 2, fogForecast toFixed 2, _fg toFixed 2]] call _step;

// crates: 3 at full, 400 to 900 m from the stand-in, tier 3 gear with night vision
_t0 = time;
waitUntil { sleep 2; count A3GM_ns_crates >= 3 || {time - _t0 > 90} };
setTimeMultiplier (_keep select 1);
private _crates = A3GM_ns_crates select { !isNull _x };
private _far = _crates apply { round (_x distance2D _u) };
private _nvg = _crates select { (itemCargo _x) findIf { "NVG" in _x || {"NVGoggles" in _x} } >= 0 };
private _items = _crates apply { count (weaponCargo _x + magazineCargo _x + itemCargo _x) };
["crates", count _crates == 3 && {_far findIf { _x < 390 || {_x > 960} } < 0} && {count _nvg == count _crates} && {_items findIf { _x < 10 } < 0},
    format ["%1 crates at %2 m, %3 items each, %4 with night vision, at %5", count _crates, _far, _items, count _nvg,
    _crates apply { mapGridPosition _x }]] call _step;

// a mission finished at night pays the faction
private _m0 = call _money;
A3A_tasksData pushBack ["A3GM_test_task", "TEST", "SUCCEEDED", time];
_t0 = time;
waitUntil { sleep 1; (call _money) >= _m0 + ("missionmoney" call A3GM_ns_fnc_val) || {time - _t0 > 30} };
A3A_tasksData deleteAt (A3A_tasksData findIf { (_x select 0) == "A3GM_test_task" });
["mission bonus", (call _money) - _m0 >= "missionmoney" call A3GM_ns_fnc_val,
    format ["faction money %1 -> %2 (bonus %3)", _m0, call _money, "missionmoney" call A3GM_ns_fnc_val]] call _step;

// an outbreak: walk the stand-in through towns until one is infested, then count its zombies
A3GM_night_forceOutbreak = true;
sleep 16;
private _towns = call A3GM_night_fnc_towns;
_towns = [_towns, [], { _x distance2D _u }, "ASCEND"] call BIS_fnc_sortBy;
private _seen = -1;
private _where = "";
{
    private _p = [_x, 0, 60, 3, 0, 0.3, 0] call BIS_fnc_findSafePos;
    if (count _p == 2) then {
        _u setPosATL [_p select 0, _p select 1, 0];
        sleep 17;
        private _n = { alive _x && {typeOf _x in A3GM_night_zclasses} } count (_x nearEntities ["Man", 170]);
        if (_n > 0) exitWith { _seen = _n; _where = mapGridPosition _x };
    };
    if (_seen > 0) exitWith {};
} forEach (_towns select [0, 10]);
private _per = round ("pertown" call A3GM_ns_fnc_val);
["outbreak size", _seen > 20 && {_seen <= _per}, format ["%1 zombies in the town at %2 (night 1 gives 20, tonight %3)", _seen, _where, _per]] call _step;

// dawn: crates gone, a bonus for the night survived (the stand-in was on from nightfall and did not die)
_m0 = call _money;
setDate [date select 0, date select 1, date select 2, 12, 0];
_t0 = time;
waitUntil { sleep 1; !A3GM_ns_dark && {A3GM_ns_crates isEqualTo []} && {(call _money) > _m0} || {time - _t0 > 40} };
sleep 3;
["crates gone", A3GM_ns_crates isEqualTo [] && {_crates findIf { !isNull _x } < 0}, format ["%1 of %2 still there", { !isNull _x } count _crates, count _crates]] call _step;
["survived bonus", (call _money) - _m0 >= "survivefaction" call A3GM_ns_fnc_val,
    format ["faction money %1 -> %2 (bonus %3)", _m0, call _money, "survivefaction" call A3GM_ns_fnc_val]] call _step;

// put it back
A3GM_night_standins = A3GM_night_standins - [_u]; deleteVehicle _u;
[_keep select 0] call A3GM_fnc_nightNo;
A3GM_zheli_on = _keep select 2; A3GM_boss_chance = _keep select 3; A3GM_weather_hold = -1;
["PASS", "FAIL"] select !_ok
