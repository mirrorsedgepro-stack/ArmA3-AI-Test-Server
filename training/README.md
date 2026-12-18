# Training a model to drive the bridge

The goal: a small model, trained on this machine with Unsloth, that turns a Game Master's request
("make the zombie waves bigger later on", "send a zombie helicopter", "crates are too far away") into the right
bridge commands, or into a file edit when no command can do it. Claude or a person checks and sends what it writes.

## The two ways to change the game

| Change | How | Takes effect |
|---|---|---|
| a number that is a setting (`TUNE` lists them) | `a3gm SET name value` | at once; kept across restarts |
| an event, the clock, the weather, a support | a bridge command (`docs/BRIDGE.md`) | at once |
| anything else: new behaviour, new gear, new text, a new setting or command | edit `bridge/functions/*.sqf` | after a build, a test on the test server and a restart |

The file-edit path, step by step:

1. Edit the SQF (the model writes a unified diff; `git apply` it).
2. `python3 bridge/build.py a3gm.pbo`
3. `test/bed.py up live --bridge a3gm.pbo && test/bed.py scenario campaign`, the matching test in
   `bridge/tests/`, and the new command or setting through `bridge/a3gm.py --container chrtest ...`
4. `test/bed.py errors && test/bed.py down`
5. Live: only with the owner's OK, through the gated install when the server is empty.

A value someone will want to change again is better made a setting once (step 3 of "Adding a command" in
docs/BRIDGE.md): from then on it is a `SET`, with no build and no restart.

## The answer format

```
a3gm <ACTION> <ARG> ...          one line per bridge command, sent in order
```diff                          a unified diff of bridge/functions/*.sqf (only when commands can't do it)
...
```
then:                            build and test steps after a diff
note: ...                        what it does, what it was before, or why nothing was sent
```

An answer with no `a3gm` line and no diff sends nothing (out of range, needs the owner, no such command).
`training/system.txt` is the system prompt every row carries: the commands, and the settings with their
defaults and ranges.

## The data

```
python3 training/generate.py --selftest    # every file edit still applies, settings parse
python3 training/generate.py               # -> training/data/train.jsonl, held.jsonl
```

* Settings rows come from the SQF itself (names, defaults, ranges), so they follow the code.
* Command rows are templates with players, grids and values filled in.
* File edits are in `training/edits.py`: a request (several wordings), the old and new text, a note. The
  generator makes the diff against the current file and refuses to build the set if one no longer applies.
* Rows from some wordings go to `held.jsonl` and are never trained on: they score the model on requests it
  has not seen.

Each row: `{"messages": [system, user, assistant], "kind": "...", "template": "..."}`.

To add material: a new wording in `WORDS` (generate.py) for a setting; a new `add(...)` in `command_rows`
for a command; a new entry in `edits.py` for a file edit (copy the `old` text exactly from the file). When a
command or setting is added to the bridge, add it to `system.txt` and `docs/BRIDGE.md` too.

## A training run

The Unsloth image and the cached base model on this machine are used as they are, in a container of their own;
the run touches no other service. Arma servers are stopped first so the run gets the CPU and GPU (the owner's
rule), and started again afterwards.

```
python3 training/generate.py
docker run --rm --name a3gm-train --gpus all --network none --ipc host \
  -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 -e HF_HOME=/hf \
  -v unsloth-studio_unsloth-hf:/hf:ro -v "$PWD/training:/work" -w /work --entrypoint python \
  unsloth/unsloth train.py data out/a3gm-r1 --epochs 3
```

Writes the LoRA adapter to `training/out/a3gm-r1/adapter` (`training/out/` is not committed). To serve it: merge
the adapter into the base model and convert to GGUF with llama.cpp (`convert_hf_to_gguf.py`, then
`llama-quantize ... Q4_K_M`), and create an Ollama model from it with `PARAMETER temperature 0.2`.

Score it, and the untrained base model for comparison:

```
python3 training/score.py training/data/held.jsonl http://127.0.0.1:11434 a3gm-r1 --think-off
python3 training/score.py training/data/held.jsonl http://127.0.0.1:11434 <base model> --think-off
```

Gemma 4 models are run with thinking off (`--think-off`): they are trained without the thinking channel.
