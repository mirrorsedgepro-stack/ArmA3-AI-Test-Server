// Each player: cannot be hurt, can jump to any mark, and gets the list of changes in the map screen.
waitUntil { !isNil "CHRI_ready" };
sleep 1;
private _addon = isClass (configFile >> "CfgPatches" >> "chr_continued_north");
// for bug reports: what this machine sees (the ground at Orlinoye is levelled to about 790 m)
diag_log text format ["chr_inspect|this machine|ground at Orlinoye %1 m|north addon loaded %2|marks %3",
	round getTerrainHeightASL [720, 14270], _addon, {_x select [0, 5] == "chri_"} count allMapMarkers];
if (!hasInterface) exitWith {};
player allowDamage false;

// jump: you, or the vehicle you drive, to the nearest clear spot
CHRI_go = {
	private _v = vehicle player;
	_v setVehiclePosition [_this, [], 15, "NONE"];
	_v setVelocity [0, 0, 0];
};
CHRI_get = { (createVehicle [_this, player getPos [15, getDir player], [], 0, "NONE"]) allowDamage false };
addMissionEventHandler ["MapSingleClick", { params ["", "_pos", "_alt"]; if (_alt) then { _pos call CHRI_go } }];

player createDiarySubject ["chri", "Map changes"];
// the last record made is the first in the list
{
	_x params ["_group", "_title", "_intro"];
	private _text = _intro + "<br/><br/>";
	{
		if (_x find format ["chri_%1_", _group] == 0 && {markerText _x != ""}) then {
			_text = _text + format ["<marker name='%1'>%2</marker> - <execute expression='%3 call CHRI_go'>go there</execute><br/>",
				_x, markerText _x, getMarkerPos _x];
		};
	} forEach allMapMarkers;
	player createDiaryRecord ["chri", [_title, _text]];
} forEach [
	["antistasi", "Antistasi markers (red)", "Markers the mod gives the Antistasi mission: the new air base and factory, and vehicle places at sites that had none. They are invisible in Antistasi; here each is a red dot. Check that the spot is flat and clear enough for a parked vehicle."],
	["place", "Rebuilt places (green)", "Places on the old map where the mod adds or removes objects."],
	["road", "New roads (orange)", "Each orange line is a new road on reshaped ground. Drive them: look for bumps, steps at the joins with old roads, and trees or rocks left on the road."],
	["north", "New northern places (blue)", "Five towns, the Orlinoye air base and the Lesopilka sawmill. The blue outline is the levelled ground. Look at the edges of the levelled ground and at how the buildings sit."]
];
player createDiaryRecord ["chri", ["How to use", "Click a name in the other pages to see it on the map; click 'go there' to jump to it, with your vehicle if you are the driver or pilot.<br/>Alt + click on the map jumps to any spot.<br/><br/><execute expression='""B_Heli_Light_01_F"" call CHRI_get'>Give me a helicopter</execute><br/><execute expression='""C_Offroad_01_F"" call CHRI_get'>Give me a car</execute><br/><br/>You cannot be hurt. Not marked, because they have no place on the map: the repaired tree and hospital-entrance configs."]];

hint parseText ((["", "<t color='#ff8080'>You do not have @chr_continued loaded: the new roads have no surface and the new town names are missing for you.</t><br/><br/>"] select !_addon)
	+ "Open the map: 'Map changes' on the left lists every change, with a link that takes you there.");
