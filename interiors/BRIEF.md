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

## Many buildings of one type
A work list names the building types, every host point, the storeys' floor heights and a budget of pieces per building (`tools/audit.py` gives the raw list).
- One place file per type, storey and layout, with every host of that layout in `"hosts"` and `"like"` set to part of the class name. Where a type has many
  hosts, make two or three layouts and deal the hosts out, so neighbours differ. `check NAME` runs every host; all must end in OK. A host whose
  neighbours get in the way (a wall through the room) goes into a file of its own.
- Real buildings (kind 1) have walking lines for AI and places for men; the check keeps pieces 0.4 m and 0.3 m off them. In small rooms that leaves
  the walls and corners: that is right. A storey that is only a corridor of walking lines, or rooms that are closed boxes on the plan, stay bare: say so.
- Fronts cannot be guessed from a picture taken from one side. Proven for the base game (h is where model +z points): chairs and benches have the backrest
  at +z, so the seat looks to h+180; fridges, office cabinets, lockers, workbenches, flat TVs, water coolers and ice boxes have their front at -z; the sofa's
  seat and the glass-fronted bookcase look to +z; a cash desk's cashier stands at +z. For anything else, draw it alone from both sides first.
- A bare model must be given by the path the game knows (`a3/<archive name with one _ as />/...`); the check refuses other spellings.
- `draw` starts five worker processes by itself.
