"""QLoRA fine-tuning of the StudyGPT tutor model. See TRAIN.md.

    python train.py --check_data       # validate the data only, no GPU or ML libraries needed
    python train.py --work_dir DIR     # train; run the same command again to resume
    python train.py --work_dir DIR --merge
"""

import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path

NAME = "studygpt-tutor"
ROLES = {"system", "user", "assistant"}
# The tutor answers directly: each assistant turn is preceded by an empty think block that is not
# trained. The Ollama template below must render turns the same way.
TEMPLATE_KWARGS = {"enable_thinking": False}
# Settings that must not change between a run and its resume.
RESUME_KEYS = ("model_id", "epochs", "max_steps", "batch_size", "grad_accum", "lr", "lora_r",
               "lora_alpha", "max_length", "seed", "no_4bit", "data_sha256")

MODELFILE = '''FROM ./{name}-Q4_K_M.gguf

TEMPLATE """{{{{- range .Messages }}}}<|im_start|>{{{{ .Role }}}}
{{{{ if eq .Role "assistant" }}}}<think>

</think>

{{{{ end }}}}{{{{ .Content }}}}<|im_end|>
{{{{ end }}}}<|im_start|>assistant
<think>

</think>

"""

PARAMETER stop "<|im_start|>"
PARAMETER stop "<|im_end|>"
PARAMETER temperature 0.7
PARAMETER top_p 0.8
PARAMETER top_k 20
PARAMETER num_ctx 8192
'''


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model_id", default="Qwen/Qwen3-4B", help="base model on Hugging Face, or a local folder")
    p.add_argument("--data_dir", type=Path, default=Path(__file__).resolve().parent / "data")
    p.add_argument("--work_dir", type=Path, default=Path("outputs"), help="keep on storage that survives disconnects")
    p.add_argument("--export_dir", type=Path, help="where --merge writes the 8 GB merged model (default: work_dir)")
    p.add_argument("--epochs", type=float, default=1)
    p.add_argument("--max_steps", type=int, default=-1, help="overrides --epochs; use a small value for a trial run")
    p.add_argument("--batch_size", type=int, default=2)
    p.add_argument("--grad_accum", type=int, default=8)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--lora_r", type=int, default=16)
    p.add_argument("--lora_alpha", type=int, default=32)
    p.add_argument("--max_length", type=int, default=2048, help="longer examples are dropped, not cut")
    p.add_argument("--save_steps", type=int, default=50)
    p.add_argument("--eval_steps", type=int, default=200)
    p.add_argument("--eval_examples", type=int, default=200, help="random validation subset; the whole set is slow")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--hub_model_id", help="optional private Hugging Face repo that mirrors the latest checkpoint")
    p.add_argument("--no_4bit", action="store_true", help="skip bitsandbytes (CPU smoke test)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check_data", action="store_true", help="validate the data and exit")
    mode.add_argument("--merge", action="store_true", help="merge the trained adapter into the base model")
    return p.parse_args(argv)


def load_jsonl(path):
    """Read one data file, stopping at the first bad line."""
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for number, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                problem = find_problem(row)
            except json.JSONDecodeError as e:
                problem = f"invalid JSON: {e}"
            if problem:
                sys.exit(f"{path}:{number}: {problem}")
            rows.append(row)
    return rows


def find_problem(row):
    messages = row.get("messages") if isinstance(row, dict) else None
    if not isinstance(messages, list) or not messages:
        return "'messages' must be a non-empty list"
    for i, m in enumerate(messages):
        if not isinstance(m, dict) or m.get("role") not in ROLES:
            return f"message {i}: role must be one of {sorted(ROLES)}"
        if not isinstance(m.get("content"), str) or not m["content"].strip():
            return f"message {i}: content must be non-empty text"
        if m["role"] == "system" and i:
            return f"message {i}: a system message is only allowed first"
        if "<think>" in m["content"] or "</think>" in m["content"]:
            return f"message {i}: content must not contain think tags"
    if messages[-1]["role"] != "assistant":
        return "the last message must be from the assistant"
    return None


def load_data(data_dir):
    train_path, val_path = data_dir / "train.jsonl", data_dir / "val.jsonl"
    if not train_path.is_file():
        sys.exit(f"missing {train_path}")
    train = load_jsonl(train_path)
    val = load_jsonl(val_path) if val_path.is_file() else []
    if not train:
        sys.exit(f"{train_path} has no examples")
    for label, rows in (("train", train), ("val", val)):
        print(f"{label}: {len(rows)} examples")
        for key in ("lang", "source", "license"):
            print(f"  {key}: {dict(Counter(str(r.get(key, 'missing')) for r in rows))}")
    return train, val


def data_hash(data_dir):
    digest = hashlib.sha256()
    for name in ("train.jsonl", "val.jsonl"):
        path = data_dir / name
        digest.update(path.read_bytes() if path.is_file() else b"")
    return digest.hexdigest()


def to_dataset(rows, tokenizer, max_length, label):
    """Keep only the messages, and drop examples too long to train on."""
    from datasets import Dataset

    kept = []
    for row in rows:
        messages = [{"role": m["role"], "content": m["content"]} for m in row["messages"]]
        ids = tokenizer.apply_chat_template(messages, tokenize=True, return_dict=True, **TEMPLATE_KWARGS)["input_ids"]
        if len(ids) <= max_length:
            kept.append({"messages": messages, "chat_template_kwargs": TEMPLATE_KWARGS})
    if len(kept) < len(rows):
        print(f"{label}: dropped {len(rows) - len(kept)} examples over {max_length} tokens")
    return Dataset.from_list(kept) if kept else None


def show_trained_text(tokenizer, messages):
    """Print what the loss is computed on, so a wrong chat template is visible at once."""
    from trl.chat_template_utils import get_training_chat_template

    out = tokenizer.apply_chat_template(
        messages,
        chat_template=get_training_chat_template(tokenizer, require_prefix_preservation=False),
        return_dict=True,
        return_assistant_tokens_mask=True,
        **TEMPLATE_KWARGS,
    )
    trained = [i for i, keep in zip(out["input_ids"], out["assistant_masks"]) if keep]
    if not trained:
        sys.exit("the chat template marks no assistant tokens, so there is nothing to train on")
    print("--- full first example ---")
    print(tokenizer.decode(out["input_ids"]))
    print("--- trained part only ---")
    print(tokenizer.decode(trained))
    print("--------------------------")


def latest_checkpoint(folder):
    """Newest complete checkpoint. trainer_state.json is written last, so a cut-off save lacks it."""
    found = [
        p for p in folder.glob("checkpoint-*")
        if p.name.split("-")[-1].isdigit() and (p / "trainer_state.json").is_file()
    ]
    return max(found, key=lambda p: int(p.name.split("-")[-1]), default=None)


def hub_checkpoint(repo_id, folder):
    """Fetch the mirrored checkpoint when the local disk was wiped."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import RepositoryNotFoundError

    try:
        snapshot_download(repo_id, allow_patterns=["last-checkpoint/*"], local_dir=folder)
    except RepositoryNotFoundError:
        return None
    path = folder / "last-checkpoint"
    return path if (path / "trainer_state.json").is_file() else None


def check_resume(args, run_file):
    settings = {k: getattr(args, k) for k in RESUME_KEYS if k != "data_sha256"}
    settings["data_sha256"] = data_hash(args.data_dir)
    if run_file.is_file():
        before = json.loads(run_file.read_text(encoding="utf-8"))
        changed = [k for k in RESUME_KEYS if before.get(k) != settings[k]]
        if changed and latest_checkpoint(run_file.parent / "checkpoints"):
            sys.exit(f"cannot resume: {', '.join(changed)} changed since this run began. Use a new --work_dir.")
    run_file.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def train(args):
    train_rows, val_rows = load_data(args.data_dir)

    import torch
    from peft import LoraConfig, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    gpu = torch.cuda.is_available()
    if not gpu and not args.no_4bit:
        sys.exit("no GPU found. Training needs a GPU runtime (Colab: Runtime > Change runtime type > T4).")

    args.work_dir.mkdir(parents=True, exist_ok=True)
    checkpoints = args.work_dir / "checkpoints"
    check_resume(args, args.work_dir / "run_config.json")

    tokenizer = AutoTokenizer.from_pretrained(args.model_id)
    tokenizer.padding_side = "right"
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    train_set = to_dataset(train_rows, tokenizer, args.max_length, "train")
    val_rows = random.Random(args.seed).sample(val_rows, min(args.eval_examples, len(val_rows)))
    val_set = to_dataset(val_rows, tokenizer, args.max_length, "val") if val_rows else None
    if train_set is None:
        sys.exit("every training example is longer than --max_length")
    show_trained_text(tokenizer, train_set[0]["messages"])

    # A T4 has no bf16 support, so everything runs in fp16.
    model_kwargs = {"dtype": torch.float16 if gpu else torch.float32}
    if not args.no_4bit:
        model_kwargs["device_map"] = {"": 0}
        model_kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float16,
        )
    model = AutoModelForCausalLM.from_pretrained(args.model_id, **model_kwargs)
    model.config.use_cache = False
    if not args.no_4bit:
        model = prepare_model_for_kbit_training(model)

    config = SFTConfig(
        output_dir=str(checkpoints),
        num_train_epochs=args.epochs,
        max_steps=args.max_steps,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_steps=0.05,  # below 1 means a share of all steps
        logging_steps=10,
        save_strategy="steps",
        save_steps=args.save_steps,
        save_total_limit=2,
        eval_strategy="steps" if val_set is not None else "no",
        eval_steps=args.eval_steps,
        max_length=args.max_length,
        assistant_only_loss=True,
        fp16=gpu,
        bf16=False,
        use_cpu=not gpu,
        report_to="none",
        seed=args.seed,
        push_to_hub=bool(args.hub_model_id),
        hub_model_id=args.hub_model_id,
        hub_strategy="checkpoint",
        hub_private_repo=True,
    )
    trainer = SFTTrainer(
        model=model,
        args=config,
        train_dataset=train_set,
        eval_dataset=val_set,
        processing_class=tokenizer,
        peft_config=LoraConfig(
            r=args.lora_r,
            lora_alpha=args.lora_alpha,
            lora_dropout=0.05,
            target_modules="all-linear",
            task_type="CAUSAL_LM",
        ),
    )

    resume = latest_checkpoint(checkpoints)
    if resume is None and args.hub_model_id:
        resume = hub_checkpoint(args.hub_model_id, args.work_dir / "from_hub")
    print(f"resuming from {resume}" if resume else "starting a new run")
    trainer.train(resume_from_checkpoint=str(resume) if resume else None)

    adapter_dir = args.work_dir / "adapter" / NAME
    trainer.save_model(str(adapter_dir))
    tokenizer.save_pretrained(adapter_dir)
    if args.hub_model_id:
        trainer.push_to_hub()
    print(f"adapter saved to {adapter_dir}")


def merge(args):
    adapter_dir = args.work_dir / "adapter" / NAME
    if not (adapter_dir / "adapter_config.json").is_file():
        sys.exit(f"no adapter in {adapter_dir}. Train first.")

    import torch
    from peft import PeftConfig, PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    # Merge into the model the adapter was trained on, whatever --model_id says.
    base_id = PeftConfig.from_pretrained(adapter_dir).base_model_name_or_path
    model = AutoModelForCausalLM.from_pretrained(base_id, dtype=torch.bfloat16, low_cpu_mem_usage=True)
    model = PeftModel.from_pretrained(model, adapter_dir).merge_and_unload()

    export_dir = args.export_dir or args.work_dir
    merged_dir = export_dir / "merged" / NAME
    model.save_pretrained(merged_dir)
    AutoTokenizer.from_pretrained(adapter_dir).save_pretrained(merged_dir)
    modelfile = export_dir / "Modelfile"
    modelfile.write_text(MODELFILE.format(name=NAME), encoding="utf-8")
    print(f"merged model saved to {merged_dir}\nOllama Modelfile written to {modelfile}")


def main():
    # The data holds Urdu and Arabic, which a Windows console cannot print by default.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    # Kaggle can offer two T4s; 4-bit training here uses one. Must be set before torch loads.
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")
    args = parse_args()
    if args.check_data:
        load_data(args.data_dir)
    elif args.merge:
        merge(args)
    else:
        train(args)


if __name__ == "__main__":
    main()
