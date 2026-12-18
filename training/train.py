"""LoRA fine-tune of a small chat model on training/data/train.jsonl with Unsloth.

Runs inside the unsloth/unsloth image (see training/README.md for the docker command); the base model must
already be in the Hugging Face cache (offline). Writes the LoRA adapter to OUT/adapter; turning it into a
GGUF for Ollama is a separate step (README).

  python train.py DATA_DIR OUT_DIR [--base unsloth/gemma-4-E4B-it] [--epochs 3] [--rank 16]
"""

import argparse
import glob
import json
import os
import sys

# Gemma 4 needs the newer transformers the Studio image keeps beside its default one
for v in sorted(glob.glob("/opt/unsloth-studio/.venv_t5_*"), reverse=True):
    site = glob.glob(f"{v}/lib/python*/site-packages")
    if site:
        sys.path.insert(0, site[0])
        break

from unsloth import FastLanguageModel  # noqa: E402  (must come before transformers/trl)
from datasets import Dataset  # noqa: E402
from trl import SFTConfig, SFTTrainer  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("data")
ap.add_argument("out")
ap.add_argument("--base", default="unsloth/gemma-4-E4B-it")
ap.add_argument("--epochs", type=float, default=3)
ap.add_argument("--rank", type=int, default=16)
ap.add_argument("--max-len", type=int, default=3072)
a = ap.parse_args()

rows = [json.loads(line)["messages"] for line in open(os.path.join(a.data, "train.jsonl"))]
print(f"{len(rows)} rows", flush=True)

model, tok = FastLanguageModel.from_pretrained(a.base, max_seq_length=a.max_len, load_in_4bit=True)
model = FastLanguageModel.get_peft_model(model, r=a.rank, lora_alpha=a.rank, lora_dropout=0,
                                         target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
                                         use_gradient_checkpointing="unsloth", random_state=7)
# prompt/completion rows: the loss is on the answer only, in the model's own chat template
ds = Dataset.from_list([{"prompt": m[:-1], "completion": m[-1:]} for m in rows])
too_long = sum(len(tok.apply_chat_template(m, tokenize=True)) > a.max_len for m in rows)
assert too_long == 0, f"{too_long} rows longer than --max-len"

trainer = SFTTrainer(model=model, tokenizer=tok, train_dataset=ds,
                     args=SFTConfig(max_length=a.max_len, completion_only_loss=True, per_device_train_batch_size=2,
                                    gradient_accumulation_steps=4, num_train_epochs=a.epochs, learning_rate=2e-4,
                                    lr_scheduler_type="linear", warmup_steps=5, logging_steps=5, optim="adamw_8bit",
                                    weight_decay=0.01, seed=7, output_dir=os.path.join(a.out, "checkpoints"), report_to="none"))
stats = trainer.train()
print(json.dumps({"loss": stats.training_loss, "seconds": stats.metrics.get("train_runtime")}), flush=True)

model.save_pretrained(os.path.join(a.out, "adapter"))
tok.save_pretrained(os.path.join(a.out, "adapter"))
print("done", flush=True)
