// Check of UNLOCK on the test server, after `bridge/a3gm.py --container chrtest UNLOCK mags CUP_arifle_M4A1 556`:
//   test/bed.py run bridge/tests/unlock.sqf 120
// Every 5.56 magazine the M4A1 takes must be in Antistasi's unlocked lists and unlimited (-1) in the arsenal; the others
// (a magazine well also holds other ammo) must not have been unlocked by it.
// Prints step|[name, pass, text] per check and the magazine list; the value is PASS or FAIL.
if (isNil "serverInitDone") exitWith { ["step", ["campaign", false, "no campaign: run scenario campaign first"]] call CHRT_out; "FAIL" };
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false }; _pass };
private _all = compatibleMagazines "CUP_arifle_M4A1";
private _mags = _all select { "556" in toLower getText (configFile >> "CfgMagazines" >> _x >> "ammo") };
private _other = _all - _mags;
["mags", _mags isNotEqualTo [], format ["%1 of %2 magazines fire 5.56: %3", count _mags, count _all, _mags]] call _step;
private _notListed = _mags select { private _c = _x; ((_c call A3A_fnc_equipmentClassToCategories) findIf { !(_c in (missionNamespace getVariable ["unlocked" + _x, []])) }) >= 0 };
["unlocked lists", _notListed isEqualTo [], format ["%1 not in their unlocked lists: %2", count _notListed, _notListed]] call _step;
private _notUnlimited = _mags select {
    private _c = _x;
    private _tab = _c call jn_fnc_arsenal_itemType;
    private _i = ((jna_dataList select _tab) apply { _x select 0 }) find _c;
    _i < 0 || {((jna_dataList select _tab) select _i select 1) != -1}
};
["unlimited in arsenal", _notUnlimited isEqualTo [], format ["%1 not unlimited: %2", count _notUnlimited, _notUnlimited]] call _step;
private _calibres = _mags apply { getText (configFile >> "CfgMagazines" >> _x >> "ammo") };
private _leaked = _other select { private _c = _x; ((_c call A3A_fnc_equipmentClassToCategories) findIf { _c in (missionNamespace getVariable ["unlocked" + _x, []]) }) >= 0 };
["5.56 only", _leaked isEqualTo [], format ["ammo kinds unlocked: %1; left locked: %2", _calibres arrayIntersect _calibres, _other]] call _step;
["PASS", "FAIL"] select !_ok
