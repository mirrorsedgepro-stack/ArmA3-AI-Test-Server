// A3GM gift: one-off money the owner asked for. Server only, own postInit. Each row is paid once: its mark
// is kept in the server profile and the campaign is saved straight after, so a restart neither pays twice
// nor loses it. Row = [mark, amount per player, amount for the rebel faction, faction total to top up to].
// A player who is off line gets it in the saved record (Antistasi loads that at the next join). A player who
// is on with the record loaded gets it on the unit too, which is what the next save writes back.
//   A3GM|gift|<mark>|each n|faction m|saved players a|on line b|faction now c
if (!isServer) exitWith {};

[] spawn {
    private _due = [
        ["A3GM_gift_20261215", 20000, 20000, 0],             // paid live 2026-12-15 15:20
        ["A3GM_gift_20261215_faction", 0, 200000, 0],        // paid live 2026-12-15 15:44
        ["A3GM_faction_600k_20261215", 0, 0, 600000],        // topped up 2026-12-15 16:35
        ["A3GM_gift_20261215_faction600k", 0, 600000, 0]
    ] select { !(profileNamespace getVariable [_x select 0, false]) };
    if (_due isEqualTo []) exitWith {};
    waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
    sleep 30;
    {
        _x params ["_key", "_each", "_faction", "_total"];
        private _online = [];
        if (_each > 0) then {
            {
                private _money = _y getOrDefault ["moneyX", missionNamespace getVariable ["initialPlayerMoney", 0]];
                if !(_money isEqualType 0) then { _money = 0 };
                _y set ["moneyX", _money + _each];
            } forEach A3A_playerSaveData;
            _online = (allPlayers - entities "HeadlessClient_F") select { _x getVariable ["canSave", false] };
            { _x setVariable ["moneyX", (_x getVariable ["moneyX", 0]) + _each, true] } forEach _online;
        };
        _faction = _faction max (_total - (server getVariable ["resourcesFIA", 0]));
        if (_faction > 0) then { [0, _faction] call A3A_fnc_resourcesFIA };
        profileNamespace setVariable [_key, true];
        diag_log text format ["A3GM|gift|%1|each %2|faction %3|saved players %4|on line %5|faction now %6",
            _key, _each, _faction, count A3A_playerSaveData, count _online, server getVariable ["resourcesFIA", 0]];
    } forEach _due;
    saveProfileNamespace;
    [] call A3A_fnc_saveLoop;
};
