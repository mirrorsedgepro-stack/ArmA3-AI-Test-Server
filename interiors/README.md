# Interiors: furnish a building, check it from every side, film it

Arma buildings come empty, and a dedicated server has no screen to look at a room on. These tools let an
agent (or a person) furnish a storey of any building **from the game's own model files**, measure the
result, look at it from any point, film it, and then prove it in the real engine on the test bed.
Nothing here starts a server or touches one, except the last step, which is a test-bed scenario.

```
tools/models.py <Arma 3 folder>            # once: copies the shapes the tools read (about 1.5 GB, stays local)
tools/furnish.py plan 5000 5000 -1.0 plan.png   # the bare storey with a 1 m grid, to design on
tools/furnish.py check example             # settle every piece, then measure
tools/furnish.py draw example out/         # a picture from every view in the file, and the plan
tools/film.py example out/example.mp4      # the room as a short film
tools/audit.py 8.8                         # which buildings have rooms and nothing in them (8.8 = height of the street); `audit.py selftest 8.8 0` checks the tool on the example
tools/furnish.py emit                      # all places -> furniture.json, only when no place has a fault
../test/bed.py scenario furniture furniture.json     # the same pieces in the real game
```

The film of the example room: [docs/media/interiors-example.mp4](../docs/media/interiors-example.mp4) (29 s).

Needs Python 3.11+ with numpy, scipy, matplotlib and Pillow; the film also needs moderngl (an EGL-capable
graphics card or Mesa) and imageio-ffmpeg. `furnish.py selftest` runs without the game's files;
`furnish.py selftest example` also proves that the wall test fails when it should.

What the check knows that a picture from one side does not show:
- A piece stands on the surface the game DRAWS (a drawn floor or table top is often 2 to 5 cm off the solid one). `emit` writes that offset
  per piece as `dip`, and `test/bed.py scenario furniture` allows for it when it measures against the solid surface in the game.
- The fixtures a building draws besides its own shape (radiators, basins, stacks of bricks) count as part of it.
- A piece on a walking line of AI soldiers or on a place for men of a real building, a thing that fell off its table, a model path the game
  does not know: each is a fault.
- What no offline check shows: whether AI soldiers still walk the building. In one two-storey house type they ended on a dining table or
  under the balcony about 8 times in 10 with the furniture in, and arrived 14 of 16 times without it, although no piece stood within 0.5 m of
  a walking line. Prove a furnished real building on the bed: walk a unit from its first place to its farthest one several times with the
  pieces shown and hidden (`hideObjectGlobal`), and compare how near he gets.
- `check` runs every building a place file names; `audit.py` lists every building of the city with the roofed floor a man reaches from the
  street and what stands there, so a whole city can be worked through type by type (BRIEF.md and REVIEW.md, "Many buildings of one type").

## How it works

1. **The city file** (`city.json`, or `$INTERIORS_CITY`) lists the buildings and whatever stands around
   them: class or model, position, direction, kind (simple object or real building). `tools/load.py`
   describes the format; a mod's own object list can be read as it is. The one here holds a single stock house.
2. **A place file** (`places/NAME.json`) is one storey or area of one building, in that building's own
   frame (x to its right, z to its front, metres). It lists the pieces, a spot a man walks in from, spots
   he must still reach, and the eye points to draw from. The same file can serve several buildings of
   the same type (`hosts`). The format is at the top of `tools/furnish.py`; `places/example.json` is a
   small house.
3. **`check`** drops each piece onto the highest surface under it (floor, table, another piece), using the
   solid shapes the game itself collides with, and then looks for:
   - a piece cutting into the building, a door or another piece;
   - a piece whose drawn shape lies behind a drawn wall (solid and drawn walls differ by up to 25 cm);
   - a piece with too little under it, or a hanging piece with no wall behind it;
   - a piece within 0.7 m of a door;
   - a piece on or near a walking line of AI soldiers (in a real building they walk along the lines of
     its `paths` shape and do not steer round furniture);
   - floor a man can no longer reach, and listed spots he cannot get to.
4. **`draw`** renders what a player would see (shapes, stand-in colours, no textures) from every eye point
   in the file, plus a plan with the roof cut off. `import furnish` gives `Place` and `picture` for any
   other eye point.
5. **`film.py`** makes a film of a place: the pieces coming in, the floor a man still reaches, four views
   at a time, and a walk through at eye height along a way the walk test found. `Film`, `Stage` and the
   camera helpers in that file build other films.
6. **`scenario furniture`** creates the pieces on the test bed and reports each one that is missing
   (a wrong model path creates nothing, without an error), each standing one that does not touch a
   surface, and each of the buildings' own places for men that a piece now fills. With `--built VARIABLE`
   it makes nothing and judges what the mod under test has built. `--keep` leaves the pieces for
   `scenario look`.

## Builder and reviewer

The tools are made for two agents that do not share work: one furnishes ([BRIEF.md](BRIEF.md)), another
tries to fault the result from angles the first did not use ([REVIEW.md](REVIEW.md)). The measuring tool
finds what can be measured; the second pair of eyes finds what is wrong but measurable only once someone
thinks of it (a radiator 5 cm off its wall, a chair facing the wrong way, a bed with its head in the
room). Findings that could be measured after all belong in `check`.

## What only the game can show

Textures, colours, light at night, frame rate with players near, and how AI really move. The test bed
answers the last two (`scenario fps`, `scenario walk`); the first three need a person in the game.

## Limits

- Bare models must be given by their path **in the game** (`a3\structures_f_enoch\furniture\...`), which
  is not always the archive's name; `scenario furniture` shows a wrong one as missing.
- A table's solid top and its drawn top can differ by a centimetre or two. The item key `dz` corrects one piece.
- Simple objects have no physics and no damage. A lamp or anything that must work is a full object (`k`: 1).
- The game's model files are not part of this repository and must not be published.
