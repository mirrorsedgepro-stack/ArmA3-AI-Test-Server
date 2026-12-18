// A3GM weather cycle: automatic weather in phases (owner, 2026-12-15). Server only, own postInit.
// Sky, rain, fog and wind are the engine's own, changed slowly. Weather Plus (when loaded) adds its client
// effects to heavy rain and thunderstorms, and rain falls as snow for players in the snowy north-west
// (x < 5700, y > 13900). Weather Plus's own start and stop functions are not used: they run game time 60
// times faster until the sky has changed, and then set it to the speed the mission started with.
//   A3GM|weather|<phase>|<minutes> min|overcast o|rain r|fog f
//   A3GM|weather|hold        cycle switched off or a manual WEATHER order is in force
// Off: action WEATHERCYCLE [0|1] (A3GM_weather_on). A manual WEATHER order holds the cycle for 30 minutes.
// Day/night pace (owner, 2026-12-18): game time runs A3GM_time_speed times real time, set once Antistasi has set
// its own (campaign setting, 1 on live). x4 = about 4 h of day and 2 h of night. Action TIMESPEED <n> changes it.
//   A3GM|time|speed n
if (!isServer) exitWith {};

A3GM_weather_on = true;
A3GM_weather_speed = 1;       // test hook: 60 makes a phase last 20 to 45 seconds
A3GM_weather_hold = -1;       // no phase before this time; A3GM_fnc_weather sets it
A3GM_weather_standins = [];   // test hook: units treated as players for the snow check
A3GM_weather_next = "";       // test hook: name of the phase to run next, once
A3GM_weather_wp = isClass (configFile >> "CfgPatches" >> "PHEN_WeatherPLUS");

A3GM_fnc_weatherCycleSwitch = {
    params [["_on", 1, [0, ""]]];
    _on = _on call A3GM_fnc_num;
    if (isNil "_on") exitWith { [false, "0 or 1"] };
    A3GM_weather_on = _on > 0;
    [true, ["off", "on"] select A3GM_weather_on]
};
if (!isNil "A3GM_actions") then { A3GM_actions set ["WEATHERCYCLE", A3GM_fnc_weatherCycleSwitch] };

A3GM_time_speed = 4;
A3GM_fnc_timeSpeed = {
    params [["_n", A3GM_time_speed, [0, ""]]];
    _n = _n call A3GM_fnc_num;
    if (isNil "_n") exitWith { [false, "0.1 to 120"] };
    if (_n < 0.1 || {_n > 120}) exitWith { [false, "0.1 to 120"] };   // the engine's range
    A3GM_time_speed = _n;
    setTimeMultiplier _n;
    // Weather Plus's Zeus modules set game time back to WP_baseTime
    if (A3GM_weather_wp) then { missionNamespace setVariable ["WP_baseTime", _n, true] };
    diag_log text format ["A3GM|time|speed %1", _n];
    [true, format ["time x%1", _n]]
};
if (!isNil "A3GM_actions") then { A3GM_actions set ["TIMESPEED", A3GM_fnc_timeSpeed] };

[] spawn {
    waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
    [] call A3GM_fnc_timeSpeed;   // after A3A_fnc_initServer's own setTimeMultiplier
    sleep (60 / A3GM_weather_speed);   // Antistasi has put the saved weather back by now
    // Weather Plus read this before Antistasi set its own speed; its Zeus modules set game time back to it
    if (A3GM_weather_wp) then { missionNamespace setVariable ["WP_baseTime", timeMultiplier, true] };

    // [name, weight, overcast, rain, fog, lightning, wind]; a pair is a range
    private _phases = [
        ["clear",     40, [0.05, 0.3], [0, 0],      [0, 0],       0,   0.1],
        ["overcast",  20, [0.6, 0.8],  [0, 0],      [0, 0.02],    0,   0.2],
        ["rain",      15, [0.75, 0.9], [0.25, 0.5], [0.01, 0.04], 0,   0.3],
        ["heavyrain",  8, [1, 1],      [0.7, 1],    [0.03, 0.06], 0.1, 0.5],
        ["thunder",    7, [1, 1],      [0.6, 0.9],  [0.02, 0.05], 1,   0.6],
        ["fog",       10, [0.3, 0.6],  [0, 0],      [0.12, 0.25], 0,   0.05]
    ];
    private _effect = "";   // the Weather Plus effect this cycle started: "", "heavyrain" or "thunder"
    private _stop = {
        if (_effect == "heavyrain") then {
            missionNamespace setVariable ["WP_heavyrain_on", false, true];
            ["heavyrain"] call PHEN_fnc_ClearJIP;
        };
        if (_effect == "thunder") then {
            // what PHEN_fnc_Reset_Thunder does, without its change of the sky and of game time
            { missionNamespace setVariable [_x, false, true] } forEach ["WP_thunder_on", "alias_thunder_1", "alias_thunder_2",
                "alias_thunder_3", "alias_rain_drops", "alias_wind_debris", "alias_local_fog", "storm_clouds"];
            missionNamespace setVariable ["screen_effect", "none", true];
            missionNamespace setVariable ["under_cover_rain", true, true];
            ["thunder"] call PHEN_fnc_ClearJIP;
        };
        _effect = "";
    };
    private _held = false;

    while { true } do {
        if (!A3GM_weather_on || {time < A3GM_weather_hold}) then {
            if (!_held) then { _held = true; diag_log text "A3GM|weather|hold" };
            sleep 15;
            continue;
        };
        _held = false;
        private _k = A3GM_weather_speed;
        private _pick = _phases selectRandomWeighted (_phases apply { _x select 1 });
        private _i = _phases findIf { (_x select 0) == A3GM_weather_next };
        if (_i >= 0) then { _pick = _phases select _i };
        A3GM_weather_next = "";
        _pick params ["_name", "", "_oc", "_rn", "_fg", "_light", "_wind"];
        private _overcast = (_oc select 0) + random ((_oc select 1) - (_oc select 0));
        private _rain = (_rn select 0) + random ((_rn select 1) - (_rn select 0));
        private _fog = (_fg select 0) + random ((_fg select 1) - (_fg select 0));
        // night scaling: darker and foggier nights later in the campaign
        if (!isNil "A3GM_ns_fnc_floors" && {A3GM_ns_on > 0}) then {
            (call A3GM_ns_fnc_floors) params ["_ocMin", "_fgMin"];
            _overcast = _overcast max _ocMin;
            _fog = _fog max _fgMin;
        };
        private _len = (1200 + random 1500) / _k;
        private _change = 300 / _k;
        _change setOvercast _overcast;
        _change setRain _rain;
        _change setFog _fog;
        _change setLightnings _light;
        _change setWindStr _wind;
        _change setGusts _wind;
        diag_log text format ["A3GM|weather|%1|%2 min|overcast %3|rain %4|fog %5", _name, round (_len / 60 * _k), _overcast toFixed 2, _rain toFixed 2, _fog toFixed 2];

        private _end = time + _len;
        private _settled = time + _change;
        while { time < _end && {A3GM_weather_on} && {time >= A3GM_weather_hold} } do {
            sleep ((15 / _k) max 1);
            if (time >= _settled) then {
                10 setRain _rain;   // the engine lets rain drift by itself
                if (A3GM_weather_wp && {_effect == ""}) then {
                    if (_name == "heavyrain" && {!(missionNamespace getVariable ["WP_heavyrain_on", false])}) then {
                        _effect = _name;
                        missionNamespace setVariable ["WP_heavyrain_on", true, true];
                        [true, true] remoteExec ["PHEN_fnc_HeavyRain_local", 0, "WP_heavyrain_effect"];
                    };
                    if (_name == "thunder" && {!(missionNamespace getVariable ["WP_thunder_on", false])}) then {
                        _effect = _name;
                        [180, 60, 300, true, true, false, "blur", true, true] spawn PHEN_fnc_alias_thunderbolt;   // the mod's own values
                    };
                };
            };
            if (A3GM_weather_wp) then {
                {
                    private _p = getPosWorld _x;
                    private _snow = (_p select 0) < 5700 && {(_p select 1) > 13900};
                    if (_snow isNotEqualTo (_x getVariable ["A3GM_weather_snow", false])) then {
                        _x setVariable ["A3GM_weather_snow", _snow];
                        // rain particles are each client's own; the snow values are Weather Plus's (fn_snowfall)
                        [_snow, {
                            // a player without the mod has no snowflake picture: leave their rain alone
                            if (!hasInterface || {!isClass (configFile >> "CfgPatches" >> "PHEN_WeatherPLUS")}) exitWith {};
                            if (_this) then {
                                ["\WeatherPLUS\data\snowflake.paa", 1, 0.01, 15, 0.1, 0.9, 0.5, 0.5, 0.02, 0.02, [0.1, 0.1, 0.1, 1], 0.1, 0.1, 5.5, 0.3, true, false] call BIS_fnc_setRain;
                            } else {
                                [] call BIS_fnc_setRain;
                            };
                        }] remoteExec ["call", _x];
                    };
                } forEach ((allPlayers - entities "HeadlessClient_F") + A3GM_weather_standins);
            };
        };
        call _stop;
    };
};
