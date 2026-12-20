"""The buildings and whatever stands around them: d[3] = class names and model paths, d[6] = rows [name number, x, y, z of the model centre in the world,
dir x y z, up x y z, kind (0 simple object, 1 full, 2 full without simulation), scale]. Read from $INTERIORS_CITY, else city.sqf or city.json in the home folder:
either {"names": [...], "rows": [...]} or a loader's data array with the names at [3] and the rows at [6] (a first comment line is skipped)."""
import json, os
BASE = os.environ.get("INTERIORS_HOME") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def read(p):
    s = open(p).read(); s = s[s.index("\n") + 1:] if s.lstrip().startswith("//") else s; d = json.loads(s.replace(chr(92), "/"))
    return d if isinstance(d, list) else [None, None, None, d["names"], [], [], d["rows"]]
p = next((q for q in (os.environ.get("INTERIORS_CITY"), BASE + "/city.sqf", BASE + "/city.json") if q and os.path.exists(q)), None)
d = read(p) if p else [None, None, None, [], [], [], []]
