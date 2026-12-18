// A3GM boss: on one night in twenty SCP-096 comes for the players (owner, 2026-12-16; Workshop 3831288043).
// Server only, own postInit; skipped without that mod. One roll at each nightfall; if it comes, 10 to 60 minutes
// into the night. First a build-up of about a minute (static, whispers, Overlord's warning), then the creature
// appears 300 to 500 m from a player (never within 500 m of the rebel headquarters) in the mod's Hunt mode:
// it screams for ten to fifteen seconds, then runs down everyone it finds, soldiers of every side included. Three waves
// of zombies (Zombies and Demons, about 20 in all) come up around it; it leaves those alone.
// It ends when it is dead, at sunrise, when no player has been within 1.5 km for 10 minutes, or when it gets
// within 300 m of the rebel headquarters (it never goes in there, and Petros is never a target). Then
// everything it made is removed.
// The mod has no editor here, so its "SCP-096 Settings" module is made by script: a game logic that carries the
// module's values and is put on the mod's list (what SCP096_fnc_module does). The mod runs the creature on the
// server; it is taken back if anything hands it to a headless client.
// With the mod "Scrambler NVGs" loaded every player is handed its goggles at the build-up (A3GM_boss_goggles).
//   A3GM|boss|night|roll yes, due in N min / roll no
//   A3GM|boss|<id>|<stage>|<detail>   stage: buildup, spawned, state, wave, dead, gone
//   A3GM|boss|skipped|<why>
// Action BOSS [0|1] switches it off (a running one leaves) / on; BOSS ["now"] sends it now.
if (!isServer) exitWith {};

A3GM_boss_on = true;
A3GM_boss_chance = 1 / 20;    // nights it comes
A3GM_boss_health = 25000;     // the mod's health pool: 1,000 is an ordinary animal, the mod's own default is 500,000
A3GM_boss_speed = 9;          // m/s when it hunts (a sprinting soldier does about 6; the mod's default is 16)
A3GM_boss_busy = false;
A3GM_boss_stop = false;
["boss.chance", "A3GM_boss_chance", 0, 1, "chance that SCP-096 comes on a night"] call A3GM_fnc_tunable;
["boss.health", "A3GM_boss_health", 1000, 500000, "SCP-096's health pool"] call A3GM_fnc_tunable;
["boss.speed", "A3GM_boss_speed", 3, 20, "SCP-096's speed in m/s when it hunts"] call A3GM_fnc_tunable;
A3GM_boss_loaded = isClass (configFile >> "CfgVehicles" >> "SCP096_Entity");
A3GM_boss_goggles = "SCPSCR_Goggles_GreenHex";   // mod "Scrambler NVGs" (Workshop 3831303912); a class that is not loaded = none

// [units]: a pair of SCRAMBLE goggles each, into the night-vision slot when it is empty. The creature does not go for
// someone who wears them switched to night vision or thermal before it has noticed them, until that one shoots it.
// Handed out when it comes, not put in the arsenal: they are thermal goggles, and unlocked there every rebel has them.
A3GM_boss_fnc_goggles = {
    if (!isClass (configFile >> "CfgWeapons" >> A3GM_boss_goggles)) exitWith {};
    {
        [[_x, A3GM_boss_goggles], {
            params ["_u", "_g"];
            if (_g in (assignedItems _u + items _u)) exitWith {};
            if (hmd _u == "") then { _u linkItem _g } else { _u addItem _g };
        }] remoteExec ["call", _x];
    } forEach _this;
};

// [player it comes for (default: a random one)]; spawn it. Also runs by day (BOSS action, tests).
A3GM_boss_fnc_run = {
    params [["_who", objNull]];
    private _players = call A3GM_night_fnc_players;
    if (isNull _who && {_players isNotEqualTo []}) then { _who = selectRandom _players };
    private _hq = markerPos "Synd_HQ";
    private _pos = [];
    private _why = call {
        if (!A3GM_boss_loaded) exitWith { "the SCP-096 mod is not loaded" };
        if (A3GM_boss_busy) exitWith { "it is already out" };
        if (missionNamespace getVariable ["A3GM_zheli_busy", false]) exitWith { "a helicopter event is running" };
        if (isNull _who) exitWith { "no player" };
        for "_i" from 1 to 30 do {
            private _q = _who getPos [320 + random 160, random 360];
            if (!surfaceIsWater _q && {(_players + [_who]) findIf { _x distance2D _q < 300 } < 0}
                && {_hq isEqualTo [0, 0, 0] || {_q distance2D _hq > 500}}) exitWith { _pos = _q };
        };
        if (_pos isEqualTo []) exitWith { "no place for it near the player" };
        ""
    };
    if (_why != "") exitWith { diag_log text format ["A3GM|boss|skipped|%1", _why] };
    A3GM_boss_busy = true;
    A3GM_boss_stop = false;
    private _id = format ["boss%1", round time];
    private _wasNight = sunOrMoon < 0.5;   // sent by day (BOSS action, tests), sunrise does not end it
    private _log = { diag_log text format ["A3GM|boss|%1|%2|%3", _id, _this select 0, (_this select 1) call A3GM_fnc_clean] };
    ["buildup", format ["for %1 at %2", name _who, mapGridPosition _pos]] call _log;

    // build-up: the net crackles, whispers in the dark, then the warning
    {
        [[], { for "_i" from 1 to 14 do {
            playSoundUI [format ["a3\dubbing_radio_f\sfx\radionoise%1.ogg", 1 + floor random 3], 2];
            sleep (0.2 + random 0.4);
        } }] remoteExec ["spawn", _x];
    } forEach (_players select { isPlayer _x });
    ["...kssshh... -ontainment brea-... kssh... do not look at its fa-... kssshhh..."] call A3GM_fnc_say;
    _players call A3GM_boss_fnc_goggles;
    sleep 12;
    { [_x, "area"] call A3GM_night_fnc_victim } forEach _players;
    sleep 20;
    [_players, "SOMETHING IS COMING", (["All stations, Overlord. Something is loose near you. It is fast and it kills what it reaches. Stand together and bring it down, or get in a vehicle and go.",
        "All stations, Overlord. Something is loose near you. It is fast and it kills what it reaches. You have been given goggles: wear them, switched to night vision, before it finds you, and it will not know your face. Shoot it and it comes for you all the same."]
        select (isClass (configFile >> "CfgWeapons" >> A3GM_boss_goggles)))] call A3GM_night_fnc_tell;
    { [_x, "anxiety"] call A3GM_night_fnc_victim } forEach _players;
    sleep 30;

    // the mod's settings module, by script (see the top of this file)
    private _mod = (createGroup [sideLogic, true]) createUnit ["Logic", _pos, [], 0, "NONE"];
    { _mod setVariable _x } forEach [["Enabled", true], ["Mode", 1], ["Roam", true], ["RoamRadius", 150],
        ["Speed", A3GM_boss_speed], ["HuntRange", 600], ["SightRange", 600], ["RageDelay", 10.3], ["AttackRange", 2.4],
        ["Health", A3GM_boss_health], ["Invincible", false], ["OpenDoors", true], ["AIVision", true], ["AttackVehicles", true]];
    private _mods = missionNamespace getVariable ["SCP096_modules", []];
    _mods pushBackUnique _mod;
    missionNamespace setVariable ["SCP096_modules", _mods];
    private _boss = (createGroup [civilian, true]) createUnit ["SCP096_Entity", _pos, [], 0, "NONE"];   // registers itself (init)
    _boss setVariable ["SCP096_health", A3GM_boss_health, true];   // the mod shows its own 500,000 until the first hit
    ["spawned", format ["%1 health %2 speed %3", mapGridPosition _boss, A3GM_boss_health, A3GM_boss_speed]] call _log;
    // its own scream reaches 250 m; everybody hears this one
    { ["SCP096_triggerScream"] remoteExec ["playSound", _x] } forEach (_players select { isPlayer _x });

    private _zeds = [];
    private _wave = 0;
    private _nextWave = time + 25;
    private _far = -1;
    private _state = "";
    private _since = time;
    private _told = (_players select { isPlayer _x }) apply { getPlayerUID _x };
    private _end = "";
    waitUntil {
        sleep 5;
        _players = call A3GM_night_fnc_players;
        if (!local _boss && {!isNull _boss}) then { (group _boss) setGroupOwner 2 };   // the mod's script runs it on the server
        // Petros is not prey: losing him costs the rebels their headquarters
        if (!isNil "petros") then { petros setVariable ["SCP096_navigationOnly", true] };
        private _s = _boss getVariable ["SCP096_state", ""];
        // On a dedicated server the scream's animation never starts, and the mod waits for its end before the hunt
        // (seen on the test server, 2026-12-16: it stood for four minutes). After the scream's length, start the hunt.
        if (_s == "DISTRESSED" && {_s == _state} && {time - _since > 8}) then { [_boss, "HUNTING"] call SCP096_fnc_setState; _s = "HUNTING" };
        if (_s != _state) then {
            _state = _s;
            _since = time;
            ["state", format ["%1 health %2 at %3", _s, _boss getVariable ["SCP096_health", -1], mapGridPosition _boss]] call _log;
        };
        if (_wave < 3 && {time >= _nextWave} && {alive _boss} && {A3GM_night_zclasses isNotEqualTo []}) then {
            _wave = _wave + 1;
            _nextWave = time + 90;
            private _made = [getPosATL _boss, [7, 7, 6] select (_wave - 1), _players] call A3GM_night_fnc_spawnZeds;
            { _x setVariable ["SCP096_navigationOnly", true] } forEach _made;   // the creature leaves them alone
            _zeds append _made;
            ["wave", format ["%1 with %2 zombies", _wave, count _made]] call _log;
            { [_x, "noise"] call A3GM_night_fnc_victim } forEach _players;
        };
        // the mod's zombies only hunt what they know about, and they see little in the dark
        private _groups = (_zeds select { alive _x }) apply { group _x };
        { private _g = _x; { _g reveal [_x, 1.5] } forEach (_players select { _x distance2D (leader _g) < 400 }) }
            forEach (_groups arrayIntersect _groups);
        // whoever joins during the fight is told once
        private _new = _players select { isPlayer _x && {!(getPlayerUID _x in _told)} };
        if (_new isNotEqualTo []) then {
            [_new, "SOMETHING IS HUNTING", format ["All stations, Overlord. The thing is loose near grid %1. It kills what it reaches.", mapGridPosition _boss]] call A3GM_night_fnc_tell;
            _told append (_new apply { getPlayerUID _x });
            _new call A3GM_boss_fnc_goggles;
        };
        if (_players findIf { _x distance2D _boss < 1500 } >= 0) then { _far = -1 } else { if (_far < 0) then { _far = time } };
        _end = call {
            if (!alive _boss) exitWith { "dead" };
            if (A3GM_boss_stop) exitWith { "switched off" };
            if (_wasNight && {sunOrMoon >= 0.5}) exitWith { "sunrise" };
            if (_far >= 0 && {time - _far > 600}) exitWith { "no player within 1.5 km for 10 minutes" };
            if (_hq isNotEqualTo [0, 0, 0] && {_boss distance2D _hq < 300}) exitWith { "it reached the rebel headquarters" };
            ""
        };
        _end != ""
    };

    if (_end == "dead") then {
        ["dead", format ["at %1, %2 zombies left", mapGridPosition _boss, { alive _x } count _zeds]] call _log;
        [_players, "IT IS DEAD", "All stations, Overlord. It is down. I did not think that could be done. Well done."] call A3GM_night_fnc_tell;
        sleep 120;   // the body stays for a look
    } else {
        ["gone", _end] call _log;
        [_players, "IT IS GONE", "All stations, Overlord. It is gone. For now."] call A3GM_night_fnc_tell;
    };
    { deleteVehicle _x } forEach _zeds;
    private _bg = group _boss;
    deleteVehicle _boss;
    if (!isNull _bg) then { deleteGroup _bg };
    missionNamespace setVariable ["SCP096_modules", (missionNamespace getVariable ["SCP096_modules", []]) - [_mod]];
    private _mg = group _mod;
    deleteVehicle _mod;
    deleteGroup _mg;
    if (!isNil "petros") then { petros setVariable ["SCP096_navigationOnly", nil] };
    A3GM_boss_busy = false;
};

A3GM_fnc_boss = {
    params [["_what", 1, [0, ""]]];
    if (!isNil {_what call A3GM_fnc_num}) then { _what = _what call A3GM_fnc_num };
    if (_what isEqualType 0) exitWith {
        A3GM_boss_on = _what > 0;
        if (!A3GM_boss_on) then { A3GM_boss_stop = true };
        [true, ["off", "on"] select A3GM_boss_on]
    };
    if (toLower _what != "now") exitWith { [false, "0, 1 or now"] };
    if (!A3GM_boss_loaded) exitWith { [false, "the SCP-096 mod is not loaded"] };
    if (A3GM_boss_busy || {missionNamespace getVariable ["A3GM_zheli_busy", false]}) exitWith { [false, "an event is already running"] };
    if ((call A3GM_night_fnc_players) isEqualTo []) exitWith { [false, "no player"] };
    [] spawn A3GM_boss_fnc_run;
    [true, "it is coming"]
};
if (!isNil "A3GM_actions") then { A3GM_actions set ["BOSS", A3GM_fnc_boss] };

if (A3GM_boss_loaded) then {
    [] spawn {
        waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
        private _night = false;
        private _due = -1;
        while { true } do {
            sleep 30;
            private _isNight = A3GM_boss_on && {sunOrMoon < 0.5};
            if (_isNight isNotEqualTo _night) then {
                _night = _isNight;
                _due = -1;
                if (_night) then {
                    if (random 1 < A3GM_boss_chance) then {
                        _due = time + 600 + random 3000;
                        diag_log text format ["A3GM|boss|night|roll yes, due in %1 min", round ((_due - time) / 60)];
                    } else {
                        diag_log text "A3GM|boss|night|roll no";
                    };
                };
            };
            // waits for a player, and for a helicopter event to end
            if (_night && {_due >= 0} && {time >= _due} && {!A3GM_boss_busy} && {!(missionNamespace getVariable ["A3GM_zheli_busy", false])}
                && {(call A3GM_night_fnc_players) isNotEqualTo []}) then {
                _due = -1;
                [] spawn A3GM_boss_fnc_run;
            };
        };
    };
};
