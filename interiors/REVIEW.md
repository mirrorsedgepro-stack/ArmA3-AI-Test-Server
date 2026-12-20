# Reviewing a furnished storey: the second agent's brief

Someone else furnished it. Assume faults are there and find them. Rules the builder had: BRIEF.md.
Change nothing in the place files; work on copies in a folder of your own. `import furnish` gives `Place`
and `picture` for any eye point.

Look from angles the builder did not use. For every room: all four corners at 1.7 m, one at 0.5 m, one
from above the middle looking down, one from each door inwards, and one from the deepest spot back to the
door. For every piece against a wall: a side view along that wall (gap, or cut?). For every thing on a
table: a close view at table height. Every room, not a sample. Read every picture yourself.

Ask of each piece: right way round? right height? touching what it stands on or hangs from? through a
wall, window, door, pipe or another piece? believable there?
Ask of each room: what is it, at a glance? Can a man walk through it fighting, turn, and get out? Would
anything trap him or an AI soldier?

Judge the numbers on your own, not through the tool's `check`: write your own small test (the bottom of
each drawn model against the drawn floor, its back against the drawn wall) for at least ten pieces.

Report a list, worst first: place file, item number and class, what is wrong, the picture that shows it,
the exact change (new x, z, h, y). Then what you checked and what you could not. No finding is a valid
result for a room. A fault the tool should have caught is a finding about the tool.

## Many buildings of one type
A file may name many hosts; its builder drew host 0 only. So: host 0 gets the full set of views; EVERY other host at least a plan and two eye-height views
from opposite corners (`Place(name, host)`), looking for what differs: a neighbour's wall coming through, a thing of the map standing where a piece is.
Fronts: test every chair, cabinet, fridge, locker, workbench, screen, bed and cash desk against its own geometry or a picture of it alone from both sides,
never against the builder's word. In our first big round six of seven reviews found pieces facing the wall. Things on a table: a close view each.
Write your changes into copies of the place files, run the tool's check on the copies, and hand back the copies: they can be adopted as they are.
