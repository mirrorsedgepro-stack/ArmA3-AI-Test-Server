// A3GM strike: sells the F1rePoint launchers (FP-1 strike drone, FP-7 / FP-9 ballistic missiles) and the MQ-99
// Wasp drones with their launcher in the rebel
// HQ vehicle shop, whatever rebel faction the campaign uses (owner's brief, 2026-12-15). Server only, own
// postInit; works without the a3gm extension. Classes of a mod that is not loaded are skipped.
// The shop runs on each client and reads the list from A3A_faction_reb and the price from the "server"
// object, so both are changed after Antistasi has published them, and the list is published again.
// List "vehiclesMedical": the only rebel list the shop shows from war level 1 that Antistasi never picks
// a vehicle from for its own use (trucks, light and AT lists feed squads, roadblocks and missions).
//   A3GM|strike|added n|skipped [classes]
if (!isServer) exitWith {};

[] spawn {
    waitUntil { sleep 5; !isNil "initVarServerCompleted" };
    private _list = A3A_faction_reb getOrDefault ["vehiclesMedical", []];
    private _skipped = [];
    private _added = 0;
    {
        _x params ["_class", "_price"];
        if (isClass (configFile >> "CfgVehicles" >> _class)) then {
            _list pushBackUnique _class;
            server setVariable [_class, _price, true];
            _added = _added + 1;
        } else {
            _skipped pushBack _class;
        };
    } forEach [
        // rebels are always independent (teamPlayer), so the mods' independent variants
        ["liutiy_fp1_zamak_launcher_ind", 3000],    // FP-1 launcher truck, 4 drones
        ["liutiy_fp1_zamak_transport_ind", 2500],   // FP-1 truck that unloads its catapult
        ["liutiy_fp1_catapult_ind", 2000],          // FP-1 catapult on its own
        ["liutiy_fp7_trailer_ind", 4000],           // FP-7 launcher trailer (towed by its reload truck)
        ["liutiy_fp7_tzm_ind", 2500],               // FP-7 reload truck
        ["liutiy_fp9_tel_ind", 8000],               // FP-9 self-propelled launcher
        ["liutiy_fp9_tzm_ind", 4000],               // FP-9 reload truck
        // MQ-99 Wasp (Workshop 3812915246, owner 2026-12-16): a jet drone thrown from a container. Park a drone
        // within 15 m of the launcher, then "Load Drone" and "Launch Drone" on the launcher (switched on below).
        ["Land_Mq99Launcher_Green", 1500],          // container launcher, holds one drone, used again
        ["JOG_I_MQ99B", 5000],                      // MQ-99B, flown from the UAV terminal: gun, 2 missiles
        ["JOG_I_MQ99A", 4000],                      // MQ-99, hunts by itself: gun, 2 anti-air missiles
        ["JOG_I_MQ99A_MK82", 5000],                 //   with 2 Mk 82 bombs
        ["JOG_I_MQ99A_AGM", 6000],                  //   with 2 guided anti-tank missiles
        ["JOG_I_MQ99A_MSL", 6000]                   //   with 10 anti-air missiles
    ];
    A3A_faction_reb set ["vehiclesMedical", _list];
    publicVariable "A3A_faction_reb";
    diag_log text format ["A3GM|strike|added %1|skipped %2", _added, _skipped];

    // Every player carries the rebels' UAV terminal, which flies the FP-1 drone (owner, 2026-12-15; the FP-7 and
    // FP-9 are fired from the action menu on the launcher and need none). Unlimited in the arsenal, and handed
    // out once per life into the GPS slot (the terminal shows the GPS map too); the GPS it replaces goes into
    // the pack. A3GM_strike_standins: test hook, units treated as players.
    //   A3GM|strike|terminal|player
    waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
    private _term = "I_UavTerminal";
    if !(_term in (missionNamespace getVariable ["unlockedUAVTerminals", []])) then { [_term] call A3A_fnc_unlockEquipment };
    private _given = createHashMap;   // player -> the unit that got its terminal
    while { true } do {
        sleep 20;
        // the MQ-99 launcher's own actions (load, unload, raise, launch) are off until its two switches are set;
        // the mod sets them from the editor or Zeus only. Also after a restart, when Antistasi puts a saved one back.
        {
            _x setVariable ["ToggleManualLoading", true, true];
            _x setVariable ["ToggleManualOperation", true, true];
        } forEach ((entities "Land_Mq99Launcher") select { !(_x getVariable ["ToggleManualOperation", false]) });
        {
            private _id = if (isPlayer _x) then { getPlayerUID _x } else { str _x };
            if (alive _x && {(_given getOrDefault [_id, objNull]) isNotEqualTo _x}) then {
                _given set [_id, _x];
                [[_x, _term], {
                    params ["_u", "_term"];
                    sleep 45;   // after Antistasi has put the saved loadout back
                    if (!alive _u || {_term in (assignedItems _u + items _u)}) exitWith {};
                    private _before = assignedItems _u;
                    _u linkItem _term;
                    { _u addItem _x } forEach (_before - assignedItems _u);
                    if !(_term in assignedItems _u) then { _u addItem _term };
                }] remoteExec ["spawn", _x];
                diag_log text format ["A3GM|strike|terminal|%1", name _x];
            };
        } forEach ((allPlayers - entities "HeadlessClient_F") + (missionNamespace getVariable ["A3GM_strike_standins", []]));
    };
};
