#!/usr/bin/env python3
"""Send one command to the A3GM bridge and print its result line.

  a3gm.py --container chrtest ACTION [ARG ...]     the test server (docker exec, result from docker logs)
  a3gm.py --spool DIR ACTION [ARG ...]             a server whose spool folder is DIR (DIR/inbox, DIR/arma.log)

ARG: a number (4, 0.5) or true/false is sent as that type; [..] as an array (JSON); anything else, and whole
numbers of four or more digits (map grids, Steam ids), as text.
Prints `ok|detail` or `fail|reason` and exits 0 or 1; exit 2 if no result came within --timeout seconds
(default 30). The bridge runs only the actions in its whitelist; see docs/BRIDGE.md.
"""

import json
import os
import subprocess
import sys
import time
import uuid


def sqf(v):
    """A Python value as text that SQF's parseSimpleArray reads back."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(sqf(x) for x in v) + "]"
    return '"' + str(v).replace('"', '""') + '"'


def arg(s):
    if s in ("true", "false"):
        return s == "true"
    if s.startswith("["):
        return json.loads(s)
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


def command_arg(s):
    """arg(), but a map grid (065123) or a Steam id stays text. Actions that want a number read it from text too."""
    return s if s.isdigit() and len(s) >= 4 else arg(s)


def result(lines, cid):
    tag = "A3GM|done|%s|" % cid
    for line in lines:
        i = line.find(tag)
        if i >= 0:
            _action, status, detail = (line[i + len(tag):].rstrip("\n").split("|", 2) + ["", ""])[:3]
            return status, detail
    return None


def main(argv):
    timeout = 30
    if "--timeout" in argv:
        i = argv.index("--timeout"); timeout = float(argv[i + 1]); del argv[i:i + 2]
    if len(argv) < 3 or argv[0] not in ("--container", "--spool"):
        sys.exit(__doc__)
    mode, where, action, args = argv[0], argv[1], argv[2].upper(), [command_arg(a) for a in argv[3:]]
    cid = uuid.uuid4().hex[:12]
    name = "%d-%s.cmd" % (time.time_ns(), cid)
    body = sqf([cid, action, args])
    start = time.time()
    if mode == "--container":
        # the test server has no spool mount: make the inbox inside it (the extension reads $A3GM_SPOOL/inbox)
        spool = subprocess.run(["docker", "exec", where, "sh", "-c", 'printf %s "${A3GM_SPOOL:-/arma3/gm_spool}"'],
                               capture_output=True, text=True, check=True).stdout
        subprocess.run(["docker", "exec", "-u", "0", where, "sh", "-c",
                        'mkdir -p "$1/inbox" && chown "$(stat -c %u:%g /home/container)" "$1" "$1/inbox"', "-", spool], check=True)
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start - 2))
        subprocess.run(["docker", "exec", "-i", where, "sh", "-c", 'cat > "$1/inbox/.$2.tmp" && mv "$1/inbox/.$2.tmp" "$1/inbox/$2"',
                        "-", spool, name], input=body, text=True, check=True)
        # the server logs to stderr
        read = lambda: subprocess.run(["docker", "logs", "--since", since, where], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, errors="replace").stdout.splitlines()
    else:
        inbox = os.path.join(where, "inbox")
        tmp = os.path.join(inbox, "." + name + ".tmp")
        if os.access(inbox, os.W_OK):
            with open(tmp, "w") as f:
                f.write(body)
            os.replace(tmp, os.path.join(inbox, name))
        else:   # the inbox belongs to the server's user
            subprocess.run(["sudo", "-n", "sh", "-c", 'cat > "$1" && chown --reference="$(dirname "$1")" "$1" && mv "$1" "$2"', "-",
                            tmp, os.path.join(inbox, name)], input=body, text=True, check=True)
        log = os.path.join(where, "arma.log")
        pos = max(0, os.path.getsize(log) - 4096) if os.path.exists(log) else 0

        def read():
            with open(log, errors="replace") as f:
                f.seek(pos)
                return f.read().splitlines()
    while time.time() - start < timeout:
        time.sleep(0.5)
        r = result(read(), cid)
        if r:
            print("%s|%s" % r)
            return 0 if r[0] == "ok" else 1
    print("fail|no result in %d s (server down, campaign not loaded, or @a3gm not loaded)" % timeout)
    return 2


def selftest():
    assert sqf(["a", 'say "hi"', 4, 0.5, True, [1, "x"]]) == '["a","say ""hi""",4,0.5,true,[1,"x"]]'
    assert [arg(s) for s in ["4", "0.5", "true", "[1,2]", "zombie", "-3"]] == [4, 0.5, True, [1, 2], "zombie", -3]
    assert [command_arg(s) for s in ["065123", "0612", "76561190000000000"]] == ["065123", "0612", "76561190000000000"]
    assert result(["12:00:01 A3GM|done|abc|ZHELI|ok|zombie helicopter launched"], "abc") == ("ok", "zombie helicopter launched")
    assert result(["A3GM|done|abd|X|ok|y"], "abc") is None


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest(); print("selftest ok"); sys.exit(0)
    sys.exit(main(sys.argv[1:]))
