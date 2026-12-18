// UNLOCK owned on the test server: test/bed.py run bridge/tests/arsenal_owned.sqf 300
// Before: every item the arsenal holds a count of. After the command: each is unlimited, or (when the campaign's rules
// keep it limited) has at least the unlock threshold in stock. Prints step|[...] lines; the value is PASS or FAIL.
if (isNil "serverInitDone") exitWith { ["step", ["campaign", false, "no campaign: run scenario campaign first"]] call CHRT_out; "FAIL" };
private _ok = true;
private _step = { params ["_name", "_pass", "_text"]; ["step", [_name, _pass, _text]] call CHRT_out; if (!_pass) then { _ok = false }; _pass };
private _count = { params ["_c"]; private _k = 0; { { if ((_x select 0) == _c) exitWith { _k = _x select 1 } } forEach _x } forEach jna_dataList; _k };
private _before = [];
{ { if ((_x select 1) > 0) then { _before pushBack (_x select 0) } } forEach _x } forEach jna_dataList;
private _unl0 = 0; { _unl0 = _unl0 + ({ (_x select 1) == -1 } count _x) } forEach jna_dataList;
["before", _before isNotEqualTo [], format ["minWeaps %1; %2 items limited (with a count), %3 unlimited; e.g. %4", minWeaps, count _before, _unl0, _before select [0, 12]]] call _step;
private _res = ["owned"] call A3GM_fnc_unlock;
["command", _res select 0, _res select 1] call _step;
private _bad = _before select {
    private _k = [_x] call _count;
    private _need = minWeaps * (if (isClass (configFile >> "CfgMagazines" >> _x)) then { 1 max getNumber (configFile >> "CfgMagazines" >> _x >> "count") } else { 1 });
    _k != -1 && {_k < _need}
};
private _still = _before select { ([_x] call _count) != -1 };
["all unlimited or in stock", _bad isEqualTo [], format ["%1 short of the threshold: %2; kept limited by the rules: %3", count _bad, _bad select [0, 10], _still select [0, 30]]] call _step;
private _unl1 = 0; { _unl1 = _unl1 + ({ (_x select 1) == -1 } count _x) } forEach jna_dataList;
["unlimited count", _unl1 > _unl0, format ["unlimited items %1 -> %2", _unl0, _unl1]] call _step;
["PASS", "FAIL"] select !_ok
