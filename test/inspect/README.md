# Inspection mission

Start at the Orlinoye air base next to a helicopter and a car. Every change the mod makes is marked
on the map (read from the mod's own data, so the marks follow the mod) and listed in the map screen
under "Map changes", each with a "go there" link. Alt + click on the map jumps anywhere. Nobody can
be hurt.

- On the private test server: `test/bed.py up inspect --idle 240`, then join by direct connect from the
  LAN or Tailscale: this machine's address, port 2402, no password. `test/bed.py down` stops it; it also stops itself after the idle time.
- On your own PC: copy this folder to `Documents\Arma 3\mpmissions\chr_inspect.chernarusredux`,
  load CUP Terrains Core, Chernarus Redux and `@chr_continued`, then Multiplayer > Host server.

The machine that hosts must load `@chr_continued` (it reshapes the ground and places the objects).
A player without it still sees the ground and the buildings, but no road surface and no new names.
