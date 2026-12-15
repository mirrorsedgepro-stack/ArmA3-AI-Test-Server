if (!isServer) exitWith {};
// Output: one log line per call, "CHRT|<tag>|<data>". test/bed.py reads these back (for scripts it
// sends, it swaps CHRT_out for its own that logs long values in parts).
CHRT_out = { diag_log text format ["CHRT|%1|%2", _this select 0, _this select 1] };
["boot", [worldName, productVersion select 2]] call CHRT_out;
// Command queue. The Linux server keeps what it first read of a file (and its size at start), so a
// file can carry one command, once. test/bed.py creates chrtest/q/<n>.sqf at a fixed size;
// file n is read 2*n seconds after boot; bed.py writes a script into a file not yet read.
[] spawn {
	private _t0 = diag_tickTime;
	private _n = 0;
	while {true} do {
		private _cur = floor ((diag_tickTime - _t0) / 2);
		while {_n < _cur} do {
			_n = _n + 1;
			private _c = loadFile format ["chrtest\q\%1.sqf", _n];
			if (_c select [0, 4] == "//ID") then {
				// compile does not know comments: cut the ID line off (bed.py strips the other comments)
				private _nl = _c find toString [10];
				[_c select [_nl + 1], _c select [0, _nl]] spawn {
					params ["_c", "_id"];
					["start", _id] call CHRT_out;
					private _r = call compile _c;
					["done", [_id, if (isNil "_r") then {"nil"} else {_r}]] call CHRT_out;
				};
			};
		};
		sleep 0.5;
	};
};
