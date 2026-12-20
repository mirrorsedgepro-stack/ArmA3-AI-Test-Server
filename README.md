# ArmA3 AI Test Server

A private Arma 3 test server that an AI agent (or a person) drives from one command. It starts a
server beside a live one, runs SQF on it and reads back what the script reports, runs packaged
tests (drives, walks, doors and ladders, route planning, ground heights, pictures from rays, a campaign
load, garrisons and towns, frame rate), writes a report and stops itself when idle. It never changes the
live server: it sees the live files through a copy-on-write overlay, or read-only (`storage = "bind"`).

```
export CHR_BED_LIVE=<container name of the live server>
test/bed.py up map --no-mod        # or: antistasi | live | inspect
test/bed.py run my_script.sqf      # prints every [tag, data] call CHRT_out
test/bed.py scenario drive 4500 9600 6100 7700
test/bed.py scenario               # lists the packaged tests
test/bed.py errors
test/bed.py down
```

`docs/TESTBED.md` is the manual. `interiors/` furnishes buildings from the game's model files, checks and films the rooms
without a server, and proves them on the bed ([interiors/README.md](interiors/README.md)).

 Several beds can run side by side with `CHR_BED_SLOT=2` (or any positive integer without leading zeros).

## What it expects

Use Linux, Docker, Python 3.11+ and noninteractive sudo for overlay mounts and file installation.
See the Settings section of docs/TESTBED.md and test/bed.example.toml. Set CHR_BED_LIVE or live.
The default image is private. Supply a local image that can run ./arma3server_x64 from
/home/container as the configured uid and gid (988 by default), with configs/basic.cfg and
the required game and Workshop files in the volume. The default uses FEX on arm64 with
/opt/x86-rootfs. For native x86-64 set entrypoint = "" and env = []. For fetch the image must
also provide /usr/bin/python3 and a workshop module under /opt/arma3 with download,
lowercase_dir, ARMA_DIR and WORKSHOP, plus the SteamCMD setup used by that module.

The map build, road checker and tools/draw.py are optional. Without the builder pass --mod DIR
containing addons/*.pbo, or --no-mod. Without draw, checks still run and skip pictures.

No licence has been chosen yet.

Only one slot can use the live profile at a time. After a crash, run `test/bed.py doctor` and review the slot step logs before cleanup. See the recovery section in the manual.
