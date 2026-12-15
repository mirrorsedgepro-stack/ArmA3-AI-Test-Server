# Stable storage proposal for issue #15

**Recommendation A** uses an immutable game release plus a private copy of changing data.
Keep the current implementation until the host owner reviews this proposal. The current
overlay points at a writable live tree. Even unrelated live writes can invalidate
OverlayFS assumptions. Stopping beds for upgrades alone leaves save and log writes exposed.

## What changes

No Arma volume was mounted in the development environment. Directory sizes, observed
writes, copy rates and startup seconds remain unmeasured. The issue describes an ext4
host without snapshots or reflinks. These are expectations from the code.

| Area | Live host | Test slot |
|---|---|---|
| Game binaries, addons, keys | Updated during maintenance | Reads |
| steamapps | Workshop updates and metadata | Reads items, fetch installs and lowercases files |
| configs including profiles | Settings, saves, profiles and logs | Reads basic.cfg and main.cfg, writes private settings, profiles and saves |
| mods, servermods | Deployments | Reads, swaps test PBOs and bridge |
| mpmissions | Deployments | Installs private missions |
| Root and user directories | Possible runtime logs, caches and Steam state | Writes server configs, testprofiles, hcprofiles, queue and temporary mods |

On the host record sizes per top-level directory, including hidden directories.
Compare file metadata before and after ten minutes including a save, then repeat for
a test run and fetch. Include creations and removals. Record only aggregate sizes
and timings. Treat any unclassified paths as writable. Measure cold and warm starts
and simultaneous slots. Use the ten startup durations and record free space before
and after each trial.

## Costs and tradeoffs

Let M be mutable bytes copied per start, R measured copy throughput in bytes per second,
W private changes including downloads, and S immutable release size. Times below are
additional seconds per startup, excluding shared game boot. Metadata and contention
need measurement, particularly with five slots.

| Option | Added time | Per-slot space | Effect |
|---|---|---|---|
| A. Stable lower layers | M/R plus mount time | M + W, plus one shared S if staging a separate release | Isolates saves and updates while retaining copy-on-write |
| B. Read-only binds | M/R plus one mount per shared path | M + W plus private copies of any writable item trees | Removes overlay dependency. Unexpected writes fail and fetch needs private staging. |
| C. Snapshot | Snapshot creation and mount time | Changed blocks retained while active plus W | Provides a point in time. Requires storage migration on this host. |
| D. Operational freeze | Time to verify maintenance state | W | Avoids planned upgrades only. Cannot cover routine live writes without pausing them. |

## Proposed lifecycle

1. Publish a versioned, immutable release containing only verified static paths.
   Pin its version until the last referencing bed and fetch job unmounts.
2. At up, copy changing paths to a new private staging directory. For live, obtain
   a consistent save at a completed checkpoint with writer coordination. Retry or
   abort if the source changes. Exclude runtime logs and old test overrides.
3. Mount the private frozen copy above the immutable release as lower layers, with
   a fresh writable upper and work directory. Keep both lower layers unchanged for
   the entire mount. Preserve slot downloads in a separate versioned layer.
4. Fetch with the bed down into a private writable staging tree. Publish a completed
   download atomically after checked unmount. Never update a mounted lower layer.
5. Before rollout, verify campaign loading, concurrent slots, failed downloads,
   crash cleanup and the mount table during a live save. Compare startup times and
   disk use against the current setup before enabling the option.
