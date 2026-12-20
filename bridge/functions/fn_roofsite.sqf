// A3GM roof site: outpost_32 in the Walled City stands on the hospital roof (owner, 2026-12-20). Server only, postInit.
// A marker has no height: Antistasi puts a site's flag, its men and everyone who fast travels there on the terrain,
// and under this city that is a sewer 54 m below the roof. This lifts them to the roof as they appear.
// Whoever walks into the sewer on his own feet is left alone: only a jump of more than 100 m counts as an arrival.
// The map mod puts the marker itself at the same x, y (designs/north.json, "inside" of krepost).
//   A3GM|roofsite|outpost_32|flag
//   A3GM|roofsite|outpost_32|arrived|name
if (!isServer) exitWith {};

// marker, the spot on the roof [x, y, metres above sea level], flat roof around it [x from, x to, y from, y to]
A3GM_roofsites = [["outpost_32", [1727, 10664, 265.75], [1726, 1744, 10657, 10667]]];

// once a second for one site: lift what is under the roof and belongs on it
A3GM_fnc_roofsite = {
    params ["_site", "_at", "_roof"];
    private _low = (_at select 2) - 5;
    private _c = markerPos _site;
    if (_c distance2D _at > 30) exitWith {};   // a map mod that has the marker elsewhere

    {
        if ((getPosASL _x) select 2 < _low) then {
            _x setPosASL [(_at select 0) + 4, (_at select 1) + 2, _at select 2];
            diag_log text format ["A3GM|roofsite|%1|flag", _site];
        };
    } forEach (nearestObjects [[_at select 0, _at select 1, getTerrainHeightASL _at], ["FlagCarrier"], 60]);

    {
        private _u = _x;
        private _p = getPosASL _u;
        private _last = _u getVariable "A3GM_roofLast";
        _u setVariable ["A3GM_roofLast", _p];
        private _jumped = !isNil "_last" && {_last distance2D _p > 100};
        if (_p distance2D _at < 60 && {_p select 2 < _low} && {alive _u}) then {
            // the site's own men once each, as they are made; a player or his squad as they arrive
            private _own = (_u getVariable ["markerX", ""]) isEqualTo _site && {!(_u getVariable ["A3GM_roofDone", false])};
            if (_own || _jumped) then {
                _u setVariable ["A3GM_roofDone", true];
                if (isNull objectParent _u) then {
                    _u setPosASL (if (isPlayer _u) then { _at } else {
                        _roof params ["_x0", "_x1", "_y0", "_y1"];
                        [_x0 + random (_x1 - _x0), _y0 + random (_y1 - _y0), _at select 2]
                    });
                    if (_jumped) then { diag_log text format ["A3GM|roofsite|%1|arrived|%2", _site, name _u] };
                } else {
                    // a vehicle goes to the site's vehicle place in the street
                    private _v = objectParent _u;
                    private _place = markerPos ((_site regexReplace ["^outpost", "outp"]) + "_vehicle");
                    if (driver _v == _u && {_place isNotEqualTo [0, 0, 0]}) then { _v setPosATL _place };
                };
            };
        };
    } forEach allUnits;
};

[] spawn {
    waitUntil { sleep 5; missionNamespace getVariable ["serverInitDone", false] };
    while { true } do {
        sleep 1;
        { _x call A3GM_fnc_roofsite } forEach A3GM_roofsites;
    };
};
