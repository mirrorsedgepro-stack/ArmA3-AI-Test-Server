// Every ladder near a point, both ways. _args: [x, y, height above sea level or false]. One row per ladder and direction:
// [class, ladder number, "up" or "down", seconds, where he ended, the far end, height off it, still on the ladder, on his feet]
_args params ["_x", "_y", "_z"];
private _p = [_x, _y, if (_z isEqualType 0) then { _z } else { getTerrainHeightASL [_x, _y] }]; private _found = [];
{
	private _o = _x;
	{
		private _ends = _x apply { _o modelToWorldWorld (_o selectionPosition [_x, "Memory"]) };
		if (count _ends == 2) then {
			private _d = selectMin (_ends apply { if (_z isEqualType 0) then { _x distance _p } else { _x distance2D _p } });
			if (_d < 5) then { if ((_ends select 0) select 2 > (_ends select 1) select 2) then { reverse _ends }; _found pushBack [_o, _forEachIndex, _ends] };
		};
	} forEach getArray (configOf _o >> "ladders");
} forEach nearestObjects [ASLToAGL _p, [], 60];
["found", _found apply { [(_x select 0) call _name, _x select 1, [(_x select 2) select 0] call _round, [(_x select 2) select 1] call _round] }] call CHRT_out;
{
	_x params ["_o", "_n", "_ends"];
	{
		_x params ["_way", "_from", "_to", "_end"];
		private _u = (createGroup [civilian, true]) createUnit ["C_man_1", [0, 0, 0], [], 0, "NONE"]; _u allowDamage false; _u setCaptive true; _u disableAI "FSM";
		_u setPosASL _from; sleep 1;
		_u action [_way, _o, _n, _end];
		private _t = time; private _off = 0;
		waitUntil { sleep 0.5; _off = if ("ladder" in toLower animationState _u || { "lad" in toLower animationState _u }) then { 0 } else { _off + 0.5 }; time - _t > 40 || { _off > 2 && { time - _t > 4 } } };
		private _q = getPosASL _u;
		["ladder", [_o call _name, _n, _way, round (time - _t), [_q] call _round, [_to] call _round, [(_q select 2) - (_to select 2)] call _round, _off == 0, isTouchingGround _u, animationState _u]] call CHRT_out;
		[_u] call _remove;
	} forEach [["ladderUp", _ends select 0, _ends select 1, 0], ["ladderDown", _ends select 1, _ends select 0, 1]];
} forEach _found;
"ok"
