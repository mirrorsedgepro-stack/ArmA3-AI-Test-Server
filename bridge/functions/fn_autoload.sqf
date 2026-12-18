// A3GM autoload: load the campaign by itself after a server start, so nobody has to #login as admin.
// Antistasi's own auto-start (mission parameter autoLoadLastGame) switches itself off when any loaded mod that
// builds on Antistasi lacks an A3A_compatibility entry ("Auto start disabled; we found extenders..."), and the
// campaign then sits in "adminwait". This does what that auto-start would have done: once the setup has waited
// for an admin for autoLoadLastGame seconds, start the newest save of this map. An admin who is in the setup
// dialog is left alone (the state is then "adminsetup"). autoLoadLastGame <= 0 in the server config = off.
//   A3GM|autoload|<game id>        A3GM|autoload|no save for this map
// shortcut: takes the newest unfinished save of this map without Antistasi's faction/DLC check; add that check
// if saves made with other mod sets ever share this profile.
if (!isServer) exitWith {};

[] spawn {
    private _wait = "autoLoadLastGame" call BIS_fnc_getParamValue;
    if (_wait <= 0) exitWith {};
    private _since = -1;
    waitUntil {
        sleep 5;
        if ((missionNamespace getVariable ["A3A_startupState", ""]) isEqualTo "adminwait") then {
            if (_since < 0) then { _since = diag_tickTime };
        } else {
            _since = -1;
        };
        !isNil "A3A_saveData" || { _since >= 0 && { diag_tickTime - _since >= _wait } }
    };
    if (!isNil "A3A_saveData") exitWith {};        // started by an admin, or by Antistasi's own auto-start

    private _saves = (call A3A_fnc_collectSaveData) select { (_x get "map") == worldName && { isNil { _x get "ended" } } };
    if (_saves isEqualTo []) exitWith { diag_log text "A3GM|autoload|no save for this map" };
    private _game = _saves select 0;               // collectSaveData returns the newest first
    _game set ["startType", "load"];
    diag_log text format ["A3GM|autoload|%1", _game get "gameID"];
    [_game] call A3A_fnc_startGame;
};
