#!/usr/bin/env python3
"""Run an SQF file on the private test server and print its CHRT output lines.

  run_sqf.py <file.sqf> [timeout s]

The same as `test/bed.py run`; kept so the tools here and older notes keep working.
"""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "test"))
import bed

bed.cli_run(sys.argv[1:]) if len(sys.argv) > 1 else sys.exit(__doc__)
