# ArmA3 AI Test Server

A private Arma 3 test server that an AI agent (or a person) drives from one command. It starts a
server beside a live one, runs SQF on it and reads back what the script reports, runs packaged
tests (AI drives, route planning, a campaign load, a soak), writes a report and stops itself when
idle. It never changes the live server: it sees the live files through a copy-on-write overlay.

```
export CHR_BED_LIVE=<container name of the live server>
test/bed.py up map                 # or: antistasi | live | inspect
test/bed.py run my_script.sqf      # prints every [tag, data] call CHRT_out
test/bed.py scenario drive 4500 9600 6100 7700
test/bed.py errors
test/bed.py down
```

`docs/TESTBED.md` is the manual. Several beds can run side by side with `CHR_BED_SLOT=2` (or any positive integer without leading zeros).

## What it expects

It was cut out of a map project (Chernarus Redux Continued) and still carries that set-up:

- Linux, Docker, passwordless `sudo` for the overlay mount, Python 3.
- A live Arma 3 server run by Pterodactyl (its files under `/var/lib/pterodactyl/volumes/<id>`)
  and the server image named in `test/bed.py` (`IMAGE`). Paths, image, CPU cores and the work
  folder `~/chr-work` are constants at the top of `test/bed.py`.
- From the map project, not in this repository: `build.sh` (what `up map` builds when no
  `--mod` is given), `tools/north.py` (`scenario roads`) and `tools/draw.py` (the pictures of
  `scenario drive` and `scenario routes`). Pass `--mod DIR` or `--no-mod` to do without the first.

No licence has been chosen yet.

Only one slot can use the live profile at a time. After a crash, run `test/bed.py doctor` and review the slot step logs before cleanup. See the recovery section in the manual.
