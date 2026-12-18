// A3GM zheli: at night Overlord may send a helicopter nobody asked for (owner, 2026-12-14; map repo issue #32).
// Server only, own postInit. One roll at each nightfall: on about one night in three a helicopter comes, 10 to 100
// minutes into the night at x4 (40 to 400 game minutes). Three times out of four it sets down six rebels who guard a player for 15 minutes.
// One time in four it carries ten zombies (Zombies and Demons) instead, who get out at the landing zone; the only
// hint is static on the radio just before the call. It lands 300 to 500 m from a player, never within 500 m of the rebel headquarters.
// The flight, the squad and the zombie rules are the bridge's own (BACKUP, fn_night.sqf).
//   A3GM|zheli|night|roll yes, due in N min / roll no
//   A3GM|zheli|<id>|<stage>|<player>|<detail>    stage: launched, aboard, landed, lost, arrived, zombies, done, gone
//   A3GM|zheli|skipped|<why>
// Action ZHELI [0|1] switches it off / on (A3GM_zheli_on); ZHELI ["good"|"zombie"] sends one now.
// Never while the boss of fn_boss.sqf is out, and the reverse.
if (!isServer) exitWith {};

A3GM_zheli_on = true;
// nights with a helicopter, the zombie share and zombies aboard: night scaling's ns.heli, ns.helizombie, ns.helizeds
A3GM_zheli_busy = false;
A3GM_zheli_window = [2400, 21600];   // [first, spread] in game seconds after nightfall (tests shorten it)

// [player, all players] -> a clear, flat, dry place 300 to 500 m from that player, 300 m from every player and
// 500 m from the rebel headquarters; [] when there is none
A3GM_zheli_fnc_lz = {
    params ["_who", "_players"];
    private _hq = markerPos "Synd_HQ";
    private _lz = [];
    for "_i" from 1 to 20 do {
        private _c = _who getPos [330 + random 140, random 360];
        private _q = [_c, 60] call A3GM_fnc_medevacLZ;
        if (_q distance2D _c > 1   // medevacLZ answers its own centre when it found no clear, flat place
            && {!surfaceIsWater _q}
            && {_q distance2D _who <= 500}
            && {(_players + [_who]) findIf { _x distance2D _q < 300 } < 0}
            && {_hq isEqualTo [0, 0, 0] || {_q distance2D _hq > 500}}) exitWith { _lz = _q };
    };
    _lz
};

// [zombie one?, player it is for (default: a random one)]; spawn it. Also runs by day (ZHELI action, tests).
A3GM_zheli_fnc_run = {
    params [["_zombie", false], ["_who", objNull]];
    private _players = call A3GM_night_fnc_players;
    if (isNull _who && {_players isNotEqualTo []}) then { _who = selectRandom _players };
    private _taken = A3GM_zheli_busy || {missionNamespace getVariable ["A3GM_boss_busy", false]};   // fn_boss.sqf
    if (_taken || {isNull _who}) exitWith {
        diag_log text format ["A3GM|zheli|skipped|%1", ["no player", "another event is running"] select _taken];
    };
    private _lz = [_who, _players] call A3GM_zheli_fnc_lz;
    if (_lz isEqualTo []) exitWith { diag_log text "A3GM|zheli|skipped|no landing spot" };
    if (_zombie && {A3GM_night_zclasses isEqualTo []}) then { _zombie = false };   // Zombies and Demons not loaded
    A3GM_zheli_busy = true;
    private _id = format ["zh%1", round time];
    private _side = side group _who;
    private _wasNight = sunOrMoon < 0.5;   // sent by day (ZHELI action, tests), dawn does not end it

    if (_zombie) then {
        // the hint: the net crackles before Overlord comes on
        {
            [[], { for "_i" from 1 to 10 do {
                playSoundUI [format ["a3\dubbing_radio_f\sfx\radionoise%1.ogg", 1 + floor random 3], 2];
                sleep (0.2 + random 0.3);
            } }] remoteExec ["spawn", _x];
        } forEach (_players select { isPlayer _x });
        ["...kssshh... -tion... kssh... -ay again... kssshhh..."] call A3GM_fnc_say;
        sleep 6;
    };
    [format ["All stations, Overlord. Support is inbound to you by helicopter. Landing zone grid %1, green smoke. Meet them there. Out.",
        mapGridPosition _lz]] call A3GM_fnc_say;

    private _heli = [_lz, _side, A3GM_backupHelis] call A3GM_fnc_spawnHeli;
    private _squad = grpNull;
    private _zeds = [];
    if (!isNull _heli) then {
        if (_zombie) then {
            { _x setCaptive true } forEach crew _heli;   // nobody shoots at it on the way in
            // The mod's zombies cannot board a vehicle (moveInCargo fails for them), so they ride fixed in the cabin, on
            // its cargo seats' places in the model, frozen until the door. On the invaders' side, like the town
            // outbreaks: hostile to the rebels and the occupants.
            private _zside = if (isNil "Invaders") then { east } else { Invaders };
            private _seats = ((_heli selectionNames 1) select { "proxy" in toLower _x && {"cargo" in toLower _x} }) apply { _heli selectionPosition [_x, 1] };
            if (_seats isEqualTo []) then { _seats = [[0, 0, -1]] };
            private _grp = grpNull;
            for "_i" from 1 to ((round ("helizeds" call A3GM_ns_fnc_val)) min count _seats) do {
                if (_i % 5 == 1) then { _grp = createGroup [_zside, true] };
                private _z = _grp createUnit [selectRandom A3GM_night_zclasses, getPos _heli, [], 0, "CAN_COLLIDE"];
                _z setCaptive true;
                _z attachTo [_heli, (_seats select (_i - 1)) vectorAdd [0, 0, -0.45]];   // feet on the floor, not on the seat
                _z enableSimulationGlobal false;
                _zeds pushBack _z;
            };
            ["zheli", _id, "aboard", _who, format ["%1 zombies in %2", count _zeds, typeOf _heli]] call A3GM_fnc_supportLog;
        } else {
            _squad = [_side, getPos _heli, 6] call A3GM_fnc_rebelSquad;
            { _x moveInCargo _heli } forEach units _squad;
        };
        ["zheli", _id, "launched", _who, format ["%1 lz %2 eta %3", ["good", "zombie"] select _zombie, mapGridPosition _lz,
            round ((_heli distance2D _lz) / 55 + 40)]] call A3GM_fnc_supportLog;
        createVehicle ["SmokeShellGreen", _lz, [], 0, "CAN_COLLIDE"];
        private _light = createVehicle ["Chemlight_green", _lz, [], 0, "CAN_COLLIDE"];   // smoke shows little at night
        private _landed = [_heli, _lz] call A3GM_fnc_medevacLand;
        if (!_landed) then {
            ["zheli", _id, "lost", _who, "helicopter"] call A3GM_fnc_supportLog;
            if (!isNull _squad) then { [_squad] call A3GM_fnc_squadRemove };
            { deleteVehicle _x } forEach _zeds;
        } else {
            ["zheli", _id, "landed", _who, mapGridPosition _heli] call A3GM_fnc_supportLog;
            createVehicle ["SmokeShellGreen", getPosATL _heli, [], 0, "CAN_COLLIDE"];
            if (_zombie) then {
                // the cargo door: where a passenger who gets out is put (a hidden stand-in gets in and out)
                private _door = _heli getPos [6, getDir _heli - 90];
                private _d = (createGroup [_side, true]) createUnit [typeOf driver _heli, getPos _heli, [], 0, "CAN_COLLIDE"];
                _d hideObjectGlobal true; _d setCaptive true;
                _d moveInCargo _heli;
                if (vehicle _d == _heli) then { moveOut _d; sleep 0.3; _door = getPosATL _d };
                deleteVehicle _d;
                // out one at a time through it, as a squad gets out
                {
                    if (alive _x && {attachedTo _x == _heli}) then {
                        detach _x;
                        _x setPosATL (_door vectorAdd [random 1.2 - 0.6, random 1.2 - 0.6, 0]);
                        _x enableSimulationGlobal true;
                        _x setCaptive false;
                        sleep (0.4 + random 0.4);
                    };
                } forEach _zeds;
                private _out = _zeds select { alive _x && {isNull attachedTo _x} };
                private _groups = _out apply { group _x };
                { _x move getPosATL _who } forEach (_groups arrayIntersect _groups);
                ["zheli", _id, "zombies", _who, format ["%1 of %2 got out at %3", count _out, count _zeds, mapGridPosition _heli]] call A3GM_fnc_supportLog;
                [_id, _who, _zeds, _wasNight] spawn {
                    params ["_id", "_who", "_zeds", "_wasNight"];
                    // until they are all dead, dawn, or no player is within 800 m of them (the outbreaks' rule)
                    waitUntil {
                        sleep 15;
                        private _alive = _zeds select { alive _x };
                        private _players = call A3GM_night_fnc_players;
                        private _groups = _alive apply { group _x };
                        // the mod's zombies only hunt what they know about, and they see little in the dark
                        { private _g = _x; { _g reveal [_x, 1.5] } forEach (_players select { _x distance2D (leader _g) < 600 }) }
                            forEach (_groups arrayIntersect _groups);
                        _alive isEqualTo [] || {_wasNight && {sunOrMoon >= 0.5}}
                            || {_players findIf { _x distance2D (_alive select 0) < 800 } < 0}
                    };
                    ["zheli", _id, "gone", _who, format ["%1 of %2 still walking", { alive _x } count _zeds, count _zeds]] call A3GM_fnc_supportLog;
                    { deleteVehicle _x } forEach _zeds;
                };
            } else {
                private _end = time + 45;
                waitUntil {
                    {
                        if (vehicle _x == _heli) then {
                            unassignVehicle _x; [_x] orderGetIn false; [_x] allowGetIn false; _x leaveVehicle _heli; moveOut _x;
                        };
                    } forEach units _squad;
                    sleep 2;
                    !alive _heli || {([_heli] call A3GM_fnc_heliPassengers) isEqualTo []} || {time > _end}
                };
                ["zheli", _id, "arrived", _who, format ["%1 rebels", { alive _x } count units _squad]] call A3GM_fnc_supportLog;
                // 15 minutes at the player's side, then gone once no player is near (logs done or lost)
                ["zheli", _id, _who, _squad] spawn A3GM_fnc_backupEscort;
                // and never past first light, so squads do not pile up over the nights
                [_squad, _wasNight] spawn {
                    params ["_squad", "_wasNight"];
                    waitUntil { sleep 60; (units _squad) isEqualTo [] || {_wasNight && {sunOrMoon >= 0.5}} };
                    { deleteVehicle _x } forEach units _squad;
                };
            };
        };
        [_heli, _lz] call A3GM_fnc_medevacLeave;
        deleteVehicle _light;
    } else {
        diag_log text "A3GM|zheli|skipped|no transport helicopter";
    };
    A3GM_zheli_busy = false;
};

A3GM_fnc_zheli = {
    params [["_what", 1, [0, ""]]];
    if (!isNil {_what call A3GM_fnc_num}) then { _what = _what call A3GM_fnc_num };
    if (_what isEqualType 0) exitWith {
        A3GM_zheli_on = _what > 0;
        [true, ["off", "on"] select A3GM_zheli_on]
    };
    private _kind = toLower _what;
    if !(_kind in ["good", "zombie"]) exitWith { [false, "0, 1, good or zombie"] };
    if (A3GM_zheli_busy || {missionNamespace getVariable ["A3GM_boss_busy", false]}) exitWith { [false, "an event is already running"] };
    if ((call A3GM_night_fnc_players) isEqualTo []) exitWith { [false, "no player"] };
    [_kind == "zombie"] spawn A3GM_zheli_fnc_run;
    [true, format ["%1 helicopter launched", _kind]]
};
if (!isNil "A3GM_actions") then { A3GM_actions set ["ZHELI", A3GM_fnc_zheli] };

[] spawn {
    waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
    private _night = false;
    private _due = -1;
    while { true } do {
        sleep 30;
        private _isNight = A3GM_zheli_on && {sunOrMoon < 0.5};
        if (_isNight isNotEqualTo _night) then {
            _night = _isNight;
            _due = -1;
            if (_night) then {
                call A3GM_ns_fnc_sync;
                if (random 1 < ("heli" call A3GM_ns_fnc_val)) then {
                    // 40 to 400 game minutes in: 10 to 100 real minutes at x4, inside the night at any pace
                    _due = time + ((A3GM_zheli_window select 0) + random (A3GM_zheli_window select 1)) / (timeMultiplier max 0.1);
                    diag_log text format ["A3GM|zheli|night|roll yes, due in %1 min", round ((_due - time) / 60)];
                } else {
                    diag_log text "A3GM|zheli|night|roll no";
                };
            };
        };
        // a night with nobody on keeps its helicopter for whoever joins before dawn
        if (_night && {_due >= 0} && {time >= _due} && {!A3GM_zheli_busy} && {!(missionNamespace getVariable ["A3GM_boss_busy", false])}
            && {(call A3GM_night_fnc_players) isNotEqualTo []}) then {
            _due = -1;
            [random 1 < ("helizombie" call A3GM_ns_fnc_val)] spawn A3GM_zheli_fnc_run;
        };
    };
};
