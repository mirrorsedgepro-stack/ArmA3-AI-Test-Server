// The server's terrain height at points. _args: [[x, y], ...]. One row per 50 points, in order.
["z", _args apply { [getTerrainHeightASL _x, 1000] call _round }, 50] call _send;
"ok"
