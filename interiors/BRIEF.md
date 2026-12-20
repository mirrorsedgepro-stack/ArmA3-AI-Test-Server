# Furnishing a storey: the builder's brief

Tool: `tools/furnish.py` (read its head first). You write only `places/<your names>.json` and pictures in
a folder of your own. No server, no `emit`, no edits to the tool: report a fault in it instead.
One file per storey and area. `plan` draws the storey with a 1 m grid; `check` must end in OK; `draw` makes the pictures.

What good looks like
- It reads at a glance as that room: furniture against walls, chairs at tables and facing them, beds with the head at a wall, screens facing their user.
- Lived-in but not random: small turns (5 to 15 degrees) on chairs.
- People fight in here: main ways 1.5 m wide, nothing within 1 m of a door or stair, no closed-off corner, some cover at waist height.
- Nothing floats, sinks, cuts a wall or another piece, stands in a window that reaches the floor, or hides a door.
- Only classes and models the server has (`size` must find them). Nothing that is a weapon, ammunition or a container with loot. Lamps only where asked for, as full objects (`k`: 1).
- Every object costs every player. Stay in your budget; one big telling piece beats five small ones.

Views: for every room at least four at eye height (1.7 m) from different corners, one low (0.6 m) along the
floor, and one through the door as a man entering sees it. Look at every picture yourself, and at the plan;
fix what is wrong and draw again until you would sign it off.

Report: the files, objects per file, what each room is, every fault you could not fix, and what only the game can show. Say what you did not check.
