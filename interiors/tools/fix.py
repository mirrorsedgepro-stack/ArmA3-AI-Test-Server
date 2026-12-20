"""fix.py PLACE INDEX CLASSPART key=value ... : change one item of a place file, only if the item there is the one meant (hand edits live in the JSON, not in the *_gen.py scripts)"""
import sys, json, os
n, i, c = sys.argv[1], int(sys.argv[2]), sys.argv[3]; p = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/places/%s.json" % n; d = json.load(open(p)); t = d["items"][i]
assert c.lower() in t["c"].lower(), "item %d of %s is %s" % (i, n, t["c"])
old = {k: t.get(k) for k in (a.split("=")[0] for a in sys.argv[4:])}; t.update({a.split("=")[0]: float(a.split("=")[1]) for a in sys.argv[4:]}); json.dump(d, open(p, "w"), indent=1); print(n, i, t["c"].split("/")[-1], old, "->", {k: t[k] for k in old})
