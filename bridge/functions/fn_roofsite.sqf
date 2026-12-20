// A3GM roof sites: outposts that stand on a roof (owner, 2026-12-20). Server only, postInit.
// A marker has no height: Antistasi puts a site's flag, its men and everyone who fast travels there on the terrain,
// and under the Walled City that is a sewer. This lifts them to the roof as they appear.
// Whoever walks in below on his own feet is left alone: only a jump of more than 100 m counts as an arrival.
// The map mod puts the marker itself at the same x, y (designs/north.json, "inside" of krepost).
//   A3GM|roofsite|outpost_32|flag
//   A3GM|roofsite|outpost_32|arrived|name
if (!isServer) exitWith {};

// Other server addons may add their own sites to this list at any time (positions are [x, y, metres above sea level]):
//   [marker, where a player arrives, where the flag stands, posts: men who hold their place, [x from, x to, y from, y to, z]
//   of open ground for the men left over, or [] to double up on the posts]
private _posts = [];
{ _posts append [[_x, 10658.5, 265.75], [_x, 10666, 265.75]] } forEach [1727, 1730, 1733, 1736, 1739, 1742];
A3GM_roofsites = (missionNamespace getVariable ["A3GM_roofsites", []]) + [
    // the hospital roof in the Walled City; the rest of the garrison stands in the street south of it
    ["outpost_32", [1727, 10664, 265.75], [1731, 10662, 265.75], _posts, [1726, 1758, 10630, 10652, 246.85]]
];

// once a second for one site: lift what is under the roof and belongs on it. _moved: everyone who jumped since the last time
A3GM_fnc_roofsite = {
    params ["_site", "_at", "_flag", "_posts", "_yard", "_moved"];
    if (markerPos _site distance2D _at > 30) exitWith {};   // a map mod that has the marker elsewhere
    private _low = (_at select 2) - 5;

    {
        if ((getPosASL _x) select 2 < _low) then {
            _x setPosASL _flag;
            diag_log text format ["A3GM|roofsite|%1|flag", _site];
        };
    } forEach (nearestObjects [[_at select 0, _at select 1, 0], ["FlagCarrier"], 60, true]);

    {
        private _u = _x;
        private _p = getPosASL _u;
        if (_p select 2 < _low && {alive _u}) then {
            private _jumped = _u in _moved && {side group _u == teamPlayer};   // only rebels fast travel
            // the site's own men as they are made, once where there is a yard to walk in; on a tower every time, because
            // Antistasi's garrison script may put a man back on the ground after the first lift. Others: as they arrive
            private _own = (_u getVariable ["markerX", ""]) isEqualTo _site && {_yard isEqualTo [] || {!(_u getVariable ["A3GM_roofDone", false])}};
            if !(_own || _jumped) exitWith {};
            _u setVariable ["A3GM_roofDone", true];
            private _v = objectParent _u;
            if (!isNull _v) exitWith {
                // a vehicle on the ground goes to the site's vehicle place in the street, if it has one; one that flies past is left alone
                private _place = markerPos ((_site regexReplace ["^outpost", "outp"]) + "_vehicle");
                if (driver _v == _u && {isTouchingGround _v} && {speed _v < 5} && {_place isNotEqualTo [0, 0, 0]}) then { _v setPosATL _place };
            };
            if (!_own) exitWith {
                _u setPosASL (if (isPlayer _u) then { _at } else { _at vectorAdd [random 2 - 1, random 2 - 1, 0] });
                diag_log text format ["A3GM|roofsite|%1|arrived|%2", _site, name _u];
            };
            private _free = _posts select { private _q = _x; allUnits findIf { alive _x && {(getPosASL _x) distance _q < 1.5} } < 0 };
            if (_free isEqualTo [] && {_yard isNotEqualTo []}) exitWith {
                _yard params ["_x0", "_x1", "_y0", "_y1", "_z"];
                private _to = [_x0, _y0, _z];
                for "_i" from 1 to 20 do {   // a spot under open sky: nothing stands on it
                    private _q = [_x0 + random (_x1 - _x0), _y0 + random (_y1 - _y0), _z];
                    if (lineIntersectsSurfaces [_q vectorAdd [0, 0, 60], _q vectorAdd [0, 0, 0.3], objNull, objNull, true, 1, "GEOM", "NONE"] isEqualTo []) exitWith { _to = _q };
                };
                _u setPosASL _to;
            };
            _u setPosASL (selectRandom ([_free, _posts] select (_free isEqualTo [])));
            // he holds his post: there is no path for AI up here, a patrol would walk off the edge
            [[_u], { (_this select 0) disableAI "PATH" }] remoteExec ["spawn", _u];
        };
    } forEach (allUnits inAreaArray [_at, 60, 60]);
};

[] spawn {
    waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
    while { true } do {
        sleep 1;
        // one list for all sites: each unit's last place may be read and written only once a round
        private _moved = allUnits select {
            private _last = _x getVariable "A3GM_roofLast";
            private _p = getPosASL _x;
            _x setVariable ["A3GM_roofLast", _p];
            !isNil "_last" && {_last distance2D _p > 100}
        };
        { (_x + [_moved]) call A3GM_fnc_roofsite } forEach A3GM_roofsites;
    };
};
