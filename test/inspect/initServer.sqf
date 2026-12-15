// Marks every change on the map. All positions come from the mod's own data files, so the
// marks cannot go out of step with the mod. Marker names: chri_<group>_<n>; initPlayerLocal.sqf
// lists every marker that has a text, by group.
private _count = createHashMap;
private _mark = {   // [group, position, text, colour, icon] -> marker
	params ["_group", "_pos", "_text", "_colour", ["_icon", "mil_dot"]];
	private _n = (_count getOrDefault [_group, 0]) + 1;
	_count set [_group, _n];
	private _m = createMarkerLocal [format ["chri_%1_%2", _group, _n], _pos];
	_m setMarkerTypeLocal _icon;
	_m setMarkerColorLocal _colour;
	_m setMarkerText _text;   // the one global command sends the whole marker
	_m
};
private _km = { format ["%1 km", (round (_this / 100)) / 10] };

// 1. Places built from objects (addons\layers): one mark per group of objects within 600 m.
{
	private _name = (_x splitString "\") select -1;
	_name = _name select [0, (count _name) - 4];
	private _group = ["place", "north"] select (_name select [0, 6] == "north_");
	if (_group == "north") then { _name = _name select [6] };
	_name = ((_name splitString "_") apply { (toUpper (_x select [0, 1])) + (_x select [1]) }) joinString " ";
	(call compile preprocessFileLineNumbers _x) params ["_hide", "_add"];
	private _clusters = [];   // [first position, sum of positions, objects]
	{
		private _p = _x select 1;
		private _i = _clusters findIf { (_x select 0) distance2D _p < 600 };
		if (_i < 0) then { _clusters pushBack [_p, _p, 1] } else {
			(_clusters select _i) params ["", "_sum", "_k"];
			(_clusters select _i) set [1, _sum vectorAdd _p];
			(_clusters select _i) set [2, _k + 1];
		};
	} forEach _add;
	{
		_x params ["", "_sum", "_k"];
		private _text = format ["%1: %2 objects added", _name, _k];
		if (_forEachIndex == 0 && {count _hide > 0}) then { _text = _text + format [", %1 removed", count _hide] };
		[_group, _sum vectorMultiply (1 / _k), _text, ["ColorGreen", "ColorBlue"] select (_group == "north"), "mil_flag"] call _mark;
	} forEach _clusters;
} forEach ((addonFiles ["chr_continued\addons\layers\", ".sqf"]) select {"\locations\" in _x});

// 2. The north (addons\north): levelled sites as outlines, new roads as lines, Antistasi markers.
private _sites = "\chr_continued\addons\north\data\sites.sqf";
if (fileExists _sites) then {
	(call compile preprocessFileLineNumbers _sites) params ["_markers", "", "_roadClear", "_padClear"];
	{
		_x params ["_pos", "_a", "_b", "_dir"];
		private _m = createMarkerLocal [format ["chri_pad_%1", _forEachIndex], _pos];
		_m setMarkerShapeLocal "RECTANGLE";
		_m setMarkerBrushLocal "Border";
		_m setMarkerColorLocal "ColorBlue";
		_m setMarkerDirLocal _dir;
		_m setMarkerSize [_a, _b];
	} forEach _padClear;
	// the road points are in order along each road; a gap of more than 30 m starts the next road
	private _roads = [[]];
	{
		private _road = _roads select -1;
		if (count _road > 0 && {(_road select -1) distance2D _x > 30}) then { _road = []; _roads pushBack _road };
		_road pushBack [_x select 0, _x select 1];
	} forEach _roadClear;
	{
		private _road = _x;
		if (count _road > 1) then {
			private _len = 0;
			private _line = [];
			{
				if (_forEachIndex > 0) then { _len = _len + (_x distance2D (_road select (_forEachIndex - 1))) };
				// every third point is enough for a line on the map
				if (_forEachIndex % 3 == 0 || {_forEachIndex == count _road - 1}) then { _line append _x };
			} forEach _road;
			private _m = createMarkerLocal [format ["chri_line_%1", _forEachIndex], _road select 0];
			_m setMarkerShapeLocal "POLYLINE";
			_m setMarkerColorLocal "ColorOrange";
			_m setMarkerPolyline _line;
			if (_len > 500) then {   // not the short streets inside a town
				["road", _road select (floor ((count _road) / 2)), format ["New road, %1", _len call _km], "ColorOrange"] call _mark;
			};
		};
	} forEach _roads;
	{
		_x params ["_name", "_pos"];
		["antistasi", _pos, _name, "ColorRed"] call _mark;
	} forEach _markers;
};

// 3. Antistasi vehicle places the mod adds to old sites (addons\antistasi), and the Altar base.
private _places = "\chr_continued\addons\antistasi\places.sqf";
if (fileExists _places) then {
	{
		_x params ["", "_name", "_pos"];
		["antistasi", _pos, _name, "ColorRed"] call _mark;
	} forEach ((call compile preprocessFileLineNumbers _places) select 0);
	["place", [8151, 9016], "Altar underground base (the Antistasi mission hid it; the mod shows it again)", "ColorGreen", "mil_flag"] call _mark;
};

// The helicopter and the car at the start. More come from the links in "Map changes".
{
	_x params ["_type", "_pos", "_dir"];
	private _v = createVehicle [_type, _pos, [], 0, "NONE"];
	_v setDir _dir;
	_v allowDamage false;
} forEach [["B_Heli_Light_01_F", [742, 14170, 0], 0], ["C_Offroad_01_F", [728, 14150, 0], 0]];

diag_log text format ["chr_inspect|marks %1", _count toArray false];
missionNamespace setVariable ["CHRI_ready", true, true];
