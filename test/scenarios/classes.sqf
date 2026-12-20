// Do these classes and models exist in the loaded mods? _args: [name, ...]. One row each: [name, found, where, addon]
{
	private _n = _x; private _row = [_n, false, "", ""];
	if ("\" in _n || { ".p3d" in toLower _n }) then {
		private _o = createSimpleObject [_n, [0, 0, 1000]];
		if (!isNull _o && { ((getModelInfo _o) select 0) != "" }) then { _row = [_n, true, "model", (_n splitString "\") param [0, ""]] };      // a wrong path gives no object; the third value of getModelInfo is false for sound models too
		deleteVehicle _o;
	} else {
		{
			private _c = configFile >> _x >> _n;
			if (isClass _c) exitWith { _row = [_n, true, _x, (configSourceAddonList _c) param [0, ""]] };
		} forEach ["CfgVehicles", "CfgWeapons", "CfgMagazines", "CfgAmmo", "CfgGroups", "CfgPatches"];
	};
	["class", _row] call CHRT_out;
} forEach _args;
"ok"
