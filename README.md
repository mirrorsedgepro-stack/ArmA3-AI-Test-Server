# ArmA3 AI Test Server

A private Arma 3 test server that an AI agent (or a person) drives from one command. It starts a
server beside a live one, runs SQF on it and reads back what the script reports, runs packaged
tests (AI drives, route planning, a campaign load, a soak), writes a report and stops itself when
idle. It never changes the live server: it sees the live files through a copy-on-write overlay.

```
export CHR_BED_LIVE=<container name of the live server>
test/bed.py up map --no-mod        # or: antistasi | live | inspect
test/bed.py run my_script.sqf      # prints every [tag, data] call CHRT_out
test/bed.py scenario drive 4500 9600 6100 7700
test/bed.py errors
test/bed.py down
```

`docs/TESTBED.md` is the manual. Several beds can run side by side with `CHR_BED_SLOT=2` or any positive slot number.

## What it expects

Use Linux, Python 3.11+, Docker and noninteractive sudo for mounts and file installs.
See [Settings](docs/TESTBED.md#settings) and [the defaults](test/bed.example.toml).
The image runs the mounted server in `/home/container` as UID/GID 988 by default.
The ARM image uses FEX and `/opt/x86-rootfs`. Set `entrypoint = ""` and remove
FEX environment entries for native x86. The volume supplies the game, Workshop items
and `configs/basic.cfg`. Fetch also needs Python and the workshop module in `/opt/arma3`.

Use `test/bed.py status --all`, `report --all` and `doctor` to review slots.
Only one slot can hold the live profile. Run `test/bed.py selftest` and
`python3 -m unittest discover -s test` without a server.

No licence has been chosen yet.
