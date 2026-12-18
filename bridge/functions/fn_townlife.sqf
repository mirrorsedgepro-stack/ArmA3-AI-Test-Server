// A3GM townlife: people and cars in a town while a player is near (owner, 2026-12-16), made by the mod
// "Ambient Life" (Workshop 3839951697) through its own functions, without Zeus. Server only, own postInit;
// does nothing without that mod.
// A player (not one in an aircraft) within 500 m of a town marker (citiesX): the town gets 12 to 20 unarmed
// civilians (half standing in groups, half walking), 3 to 5 parked cars and 1 or 2 driving, by the town's
// population, inside the marker's radius (80 to 200 m). They run from shots (the mod's reaction, 300 m).
// No player within 700 m for 3 minutes: everything made there is deleted (a car with a player in it stays).
// At most A3GM_townlife_max towns at once, none in a destroyed town, none new while the server is under 20 fps.
// The people are plain civilians of the mod: Antistasi does not know them (no town support change when one
// dies), but they count in its "civilians alive" total, so it makes fewer of its own while they are there.
//   A3GM|townlife|start|faction F, n towns
//   A3GM|townlife|<town>|on n people m cars      A3GM|townlife|<town>|off
// Action TOWNLIFE [0|1] switches it off (all towns are cleared) / on.
if (!isServer) exitWith {};

A3GM_townlife_on = true;
A3GM_townlife_max = 3;
A3GM_townlife_faction = "CUP_C_CHERNARUS";   // people and cars (CfgFactionClasses); the base game's civilians when it has none
A3GM_townlife_towns = createHashMap;   // town marker -> [what was made there, time a player was last near]

A3GM_fnc_townlife = {
    params [["_on", 1, [0, ""]]];
    _on = _on call A3GM_fnc_num;
    if (isNil "_on") exitWith { [false, "0 or 1"] };
    A3GM_townlife_on = _on > 0;
    [true, ["off", "on"] select A3GM_townlife_on]
};
if (!isNil "A3GM_actions") then { A3GM_actions set ["TOWNLIFE", A3GM_fnc_townlife] };

if (isNil "towa_LC_fnc_spawn") exitWith {};

[] spawn {
    waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
    private _fac = A3GM_townlife_faction;
    if (([_fac] call towa_LC_fnc_getMenTypes) isEqualTo []) then { _fac = "CIV_F" };
    [_fac] call towa_LC_fnc_getCarTypes;   // both lists read all of CfgVehicles once: here, not when the first town fills
    diag_log text format ["A3GM|townlife|start|faction %1, %2 towns", _fac, count citiesX];

    while { true } do {
        sleep 15;
        private _players = (call A3GM_night_fnc_players) select { !(vehicle _x isKindOf "Air") };
        {
            private _town = _x;
            private _pos = markerPos _town;
            private _state = A3GM_townlife_towns getOrDefault [_town, []];
            private _d = if (_players isEqualTo []) then { 1e9 } else { selectMin (_players apply { _x distance2D _pos }) };
            if (_state isEqualTo []) then {
                if (A3GM_townlife_on && {_d < 500} && {count A3GM_townlife_towns < A3GM_townlife_max}
                    && {!(_town in destroyedSites)} && {diag_fps > 20}) then {
                    private _k = ((((server getVariable [_town, [100]]) select 0) max 0) min 400) / 400;
                    private _radius = (((markerSize _town) select 0) max 80) min 200;
                    private _before = +(missionNamespace getVariable ["towa_LC_all", []]);
                    // [centre, radius, people, share standing, people's faction, keep weapons, parked, driving,
                    //  most passengers, cars' faction, react to shots, shown in Zeus, hearing range]
                    [_pos, _radius, 12 + round (8 * _k), 0.5, _fac, false, 3 + round (2 * _k), [1, 2] select (_k > 0.5),
                        2, _fac, true, false, 300] call towa_LC_fnc_spawn;
                    private _made = (missionNamespace getVariable ["towa_LC_all", []]) - _before;
                    A3GM_townlife_towns set [_town, [_made, time]];
                    private _cars = { !(_x isKindOf "CAManBase") } count _made;
                    diag_log text format ["A3GM|townlife|%1|on %2 people %3 cars", _town, (count _made) - _cars, _cars];
                };
            } else {
                if (_d < 700) then { _state set [1, time] };
                if (!A3GM_townlife_on || {time - (_state select 1) > 180} || {_town in destroyedSites}) then {
                    {
                        if ((crew _x) findIf { isPlayer _x } < 0) then {
                            if !(_x isKindOf "CAManBase") then { { deleteVehicle _x } forEach (crew _x) };
                            deleteVehicle _x;
                        };
                    } forEach ((_state select 0) select { !isNull _x });
                    // a few seconds later, when they are gone: the mod drops them from its list and stops listening for shots when none is left
                    [_pos] spawn { sleep 5; [_this select 0, 0] call towa_LC_fnc_clear };
                    A3GM_townlife_towns deleteAt _town;
                    diag_log text format ["A3GM|townlife|%1|off", _town];
                };
            };
        } forEach citiesX;
    };
};
