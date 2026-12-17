// A3GM resource point: Studenoye, the village in the north-west mountains, is a resource point and no
// longer a town (owner, 2026-12-15). Server only, preInit. Three parts:
// 1. config.cpp lists vill_Studenoye in the map's disabledTowns, so Antistasi makes no town of it.
// 2. Marker resource_12 over the village, made before Antistasi reads the markers: a script spawned at
//    preInit runs right after the mission loads and before initServer.sqf (as chr_continued does it).
// 3. Antistasi saves town support as a list in town order and drops the whole list when the number of
//    towns has changed. Put the saved values back by name, once; the next save has the new order.
// shortcut: no vehicle place marker (reso_12_vehicle_1), so no parked truck; add one when a flat spot is surveyed.
//   A3GM|respoint|resource_12 at Studenoye
//   A3GM|respoint|garrison n   (first load only)
//   A3GM|respoint|town support restored for n towns|m of them not at the starting values   (or: nothing to restore)
if (!isServer || {toLower worldName != "chernarusredux"}) exitWith {};

0 spawn { isNil {
    private _all = allMapMarkers;
    if (!("Synd_HQ" in _all) || {"resource_12" in _all}) exitWith {};   // not Antistasi, or the mission has it
    private _m = createMarkerLocal ["resource_12", [278, 15701]];   // open ground, 18 m from the nearest house (the flag stands here)
    _m setMarkerShapeLocal "RECTANGLE";
    _m setMarkerTypeLocal "Empty";
    _m setMarkerDirLocal 0;
    _m setMarkerAlphaLocal 0;
    _m setMarkerSize [90, 80];
    diag_log text "A3GM|respoint|resource_12 at Studenoye";
} };

[] spawn {
    waitUntil { sleep 2; missionNamespace getVariable ["serverInitDone", false] };
    // A site the save does not know loads with no garrison: give it the one a new campaign would.
    private _militia = (A3A_faction_occ get "groupsMilitiaSquads") + (A3A_faction_occ get "groupsMilitiaMedium");
    if ("resource_12" in resourcesX && {(garrison getVariable ["resource_12", []]) isEqualTo []}
        && {sidesX getVariable ["resource_12", sideUnknown] == Occupants} && {_militia isNotEqualTo []}) then {
        private _n = ["resource_12"] call A3A_fnc_garrisonSize;
        private _g = [];
        while { count _g < _n } do { _g append (selectRandom _militia) };
        _g resize _n;
        garrison setVariable ["resource_12", _g, true];
        diag_log text format ["A3GM|respoint|garrison %1", _n];
    };

    private _old = ("(toLower getText (_x >> 'type') in ['namecitycapital','namecity','namevillage','citycenter']) && {getText (_x >> 'Name') != ''}"
        configClasses (configFile >> "CfgWorlds" >> worldName >> "Names")) apply { getText (_x >> "Name") };
    private _gov = ["prestigeOPFOR"] call A3A_fnc_returnSavedStat;
    private _reb = ["prestigeBLUFOR"] call A3A_fnc_returnSavedStat;
    if (isNil "_gov" || {isNil "_reb"} || {count citiesX == count _old} || {count _gov != count _old} || {count _reb != count _old}) exitWith {
        diag_log text format ["A3GM|respoint|nothing to restore|towns %1 of %2", count citiesX, count _old];
    };
    private _done = 0;
    private _moved = 0;   // towns whose saved support is not the starting 75 / 0
    {
        private _i = _old find _x;
        private _data = A3A_townData get _x;
        if (_i >= 0 && {!isNil "_data"}) then {
            _data set [2, _gov select _i];
            _data set [3, _reb select _i];
            A3A_townData set [_x, _data];
            _done = _done + 1;
            if ((_gov select _i) != 75 || {(_reb select _i) != 0}) then { _moved = _moved + 1 };
        };
    } forEach citiesX;
    publicVariable "A3A_townData";
    diag_log text format ["A3GM|respoint|town support restored for %1 towns|%2 of them not at the starting values", _done, _moved];
};
