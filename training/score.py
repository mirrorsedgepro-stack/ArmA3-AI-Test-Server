#!/usr/bin/env python3
"""Score a model on held-back rows: are its bridge commands exactly the expected ones?

  python3 training/score.py training/data/held.jsonl http://127.0.0.1:11434 MODEL [--think-off]

Talks to an Ollama server (/api/chat). A row counts as right when the model's `a3gm ...` lines equal the
expected ones, in order; for a file edit, when every +/- line of the expected diff appears in its answer.
Prints one line per row and the total.
"""

import json
import sys
import urllib.request


def cmds(text):
    return [line.strip() for line in text.splitlines() if line.strip().startswith("a3gm ")]


def changed(text):
    return {line[1:].strip() for line in text.splitlines()
            if line[:1] in "+-" and not line.startswith(("+++", "---")) and line[1:].strip()}


def right(want, got):
    if "```diff" in want:
        return changed(want) <= changed(got)
    return cmds(want) == cmds(got)


def ask(url, model, messages, think_off):
    body = {"model": model, "messages": messages, "stream": False, "options": {"temperature": 0}}
    if think_off:
        body["think"] = False
    req = urllib.request.Request(url.rstrip("/") + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=300))["message"]["content"]


def main():
    if sys.argv[1:] == ["--selftest"]:
        assert right("a3gm SET a 1\nnote: x", "a3gm SET a 1\nnote: y")
        assert not right("a3gm SET a 1", "a3gm SET a 2")
        assert right("```diff\n-x\n+y\n```", "here\n```diff\n-x\n+y\n+z\n```")
        print("ok")
        return
    path, url, model = sys.argv[1:4]
    think_off = "--think-off" in sys.argv
    rows = [json.loads(line) for line in open(path)]
    n = 0
    for r in rows:
        m = r["messages"]
        got = ask(url, model, m[:2], think_off)
        ok = right(m[2]["content"], got)
        n += ok
        print(f"{'ok ' if ok else 'BAD'} {r['kind']:8} {m[1]['content'][:60]!r} -> {' | '.join(cmds(got))[:80]}", flush=True)
    print(f"{n}/{len(rows)} right")


if __name__ == "__main__":
    main()
