"""Train and resume a pinned Qwen adapter on a verified frozen release."""

import argparse
import fcntl
import json
import random
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

from prepare_training_data import digest, prepare
from qlora_smoke import MODEL, REVISION


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("config", "release", "benchmark", "output", "gpu-lock"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    parser.add_argument("--stop-after", type=int)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--rig-release", type=Path)
    args = parser.parse_args()

    with args.gpu_lock.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        train(args)


def train(args):
    import torch
    from peft import (
        LoraConfig,
        PeftModel,
        get_peft_model,
        prepare_model_for_kbit_training,
    )
    from transformers import (
        AutoModelForImageTextToText,
        AutoTokenizer,
        BitsAndBytesConfig,
    )

    config = json.loads(args.config.read_text())
    steps = config["steps"]
    stop = steps if args.stop_after is None else args.stop_after
    accumulation = config["gradient_accumulation"]
    cadence = config["checkpoint_every"]
    if min(steps, accumulation, cadence, stop) < 1 or stop > steps:
        raise ValueError("Invalid step, checkpoint or accumulation configuration.")
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("This runner requires BF16-capable CUDA.")
    torch.manual_seed(config["seed"])
    random.seed(config["seed"])
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    rows = prepare(args.release, args.benchmark, tokenizer, config["max_tokens"])
    manifest = (args.release / "manifest.json").read_bytes()
    entries = json.loads(manifest)["assets"]
    rig_identity = {}
    if args.rig_release:
        rig = args.rig_release
        rig_benchmark = rig / "benchmark.json"
        rig_rows = prepare(rig, rig_benchmark, tokenizer, config["max_tokens"])
        rig_manifest = (rig / "manifest.json").read_bytes()
        rig_audit = json.loads((rig / "audit.json").read_bytes())
        benchmark_hash = digest(args.benchmark.read_bytes())
        if (
            rig_audit["geometry_manifest_sha256"] != digest(manifest)
            or rig_audit["static_benchmark_sha256"] != benchmark_hash
        ):
            raise ValueError(
                "The rig release was frozen against different geometry data."
            )
        entries.extend(json.loads(rig_manifest)["assets"])
        rows.extend(rig_rows)
        rig_identity = {
            "rig_manifest_sha256": digest(rig_manifest),
            "rig_benchmark_sha256": digest(rig_benchmark.read_bytes()),
        }
    validation_families = set(config["validation_families"])
    families = {entry["family"] for entry in entries}
    if not validation_families or not validation_families < families:
        raise ValueError(
            "Validation must select known release families and leave training rows."
        )
    training, validation = [], []
    for row, entry in zip(rows, entries, strict=True):
        target = validation if entry["family"] in validation_families else training
        target.append({**row, "task_kind": entry.get("task_kind", "static_asset")})
    identity = {
        **rig_identity,
        "model": MODEL,
        "revision": REVISION,
        "config": config,
        "manifest_sha256": digest(manifest),
        "benchmark_sha256": digest(args.benchmark.read_bytes()),
        "runner_sha256": digest(Path(__file__).read_bytes()),
        "loader_sha256": digest(
            Path(__file__).with_name("prepare_training_data.py").read_bytes()
        ),
        "versions": {
            name: version(name)
            for name in ("torch", "transformers", "accelerate", "peft", "bitsandbytes")
        },
        "gpu": torch.cuda.get_device_name(),
        "cuda": torch.version.cuda,
    }
    start = 0
    if args.resume:
        record = json.loads((args.resume / "run.json").read_text())
        if record["identity"] != identity:
            raise ValueError("Checkpoint run identity differs.")
        start = record["step"]
        if not 0 < start < stop:
            raise ValueError("Checkpoint must precede the requested stop step.")
        state = torch.load(
            args.resume / "training.pt", map_location="cpu", weights_only=True
        )
    elif args.output.exists():
        raise FileExistsError(args.output)
    args.output.mkdir(parents=True, exist_ok=bool(args.resume))
    if any(
        (args.output / f"step-{step:06d}").exists()
        for step in range(start + 1, stop + 1)
    ):
        raise FileExistsError(
            "Output already has a checkpoint in the requested step range."
        )

    torch.cuda.reset_peak_memory_stats()
    base = AutoModelForImageTextToText.from_pretrained(
        MODEL,
        revision=REVISION,
        device_map={"": 0},
        dtype=torch.bfloat16,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        ),
    )
    base.config.use_cache = False
    base = prepare_model_for_kbit_training(
        base, gradient_checkpointing_kwargs={"use_reentrant": False}
    )
    # PEFT's generic k-bit preparation also upcasts the frozen vision tower.
    # Restore its inference dtype because this text-only run never invokes it.
    for name, module in base.named_modules():
        if name.endswith(".visual"):
            module.to(dtype=torch.bfloat16)
    if args.resume:
        model = PeftModel.from_pretrained(
            base, args.resume / "adapter", is_trainable=True
        )
    else:
        model = get_peft_model(
            base,
            LoraConfig(
                r=config["rank"],
                lora_alpha=config["alpha"],
                target_modules=config["target_modules"],
                bias="none",
            ),
        )
    parameters = {name: p for name, p in model.named_parameters() if p.requires_grad}
    if not parameters or any(".language_model." not in name for name in parameters):
        raise ValueError("Expected only trainable language adapters.")
    model.train()
    if not model.is_gradient_checkpointing:
        raise RuntimeError("Activation checkpointing is inactive.")
    optimizer = torch.optim.AdamW(
        parameters.values(),
        lr=config["learning_rate"],
        weight_decay=config["weight_decay"],
    )
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda step: max(0, 1 - step / steps)
    )
    if args.resume:
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        torch.set_rng_state(state["cpu_rng"])
        torch.cuda.set_rng_state(state["cuda_rng"])
        random.setstate(state["python_rng"])

    def forward(row):
        inputs = torch.tensor([row["input_ids"]], device="cuda")
        labels = torch.tensor(row["labels"][1:], device="cuda")
        predictors = (labels != -100).nonzero(as_tuple=True)[0]
        # Logits at position i predict label i+1. The pinned Qwen model
        # can project just the selected positions into its vocabulary.
        logits = model(
            input_ids=inputs,
            logits_to_keep=predictors,
            use_cache=False,
        ).logits[0]
        return torch.nn.functional.cross_entropy(logits.float(), labels[predictors])

    # Cycle through independently seeded epoch shuffles. Sample order is a
    # function of the absolute microbatch index and survives restart.
    epoch = None
    for step in range(start + 1, stop + 1):
        optimizer.zero_grad(set_to_none=True)
        tokens, loss_sum = 0, 0.0
        task_losses = {}
        learning_rate = optimizer.param_groups[0]["lr"]
        started = time.monotonic()
        for index in range((step - 1) * accumulation, step * accumulation):
            current_epoch, position = divmod(index, len(training))
            if current_epoch != epoch:
                epoch = current_epoch
                order = random.Random(config["seed"] + epoch).sample(
                    training, len(training)
                )
            row = order[position]
            loss = forward(row)
            if not torch.isfinite(loss):
                raise RuntimeError(f"Nonfinite loss at step {step}.")
            (loss / accumulation).backward()
            loss_value = loss.item()
            loss_sum += loss_value
            task_losses.setdefault(row["task_kind"], []).append(loss_value)
            tokens += len(row["input_ids"])
        torch.nn.utils.clip_grad_norm_(
            parameters.values(), 1.0, error_if_nonfinite=True
        )
        optimizer.step()
        scheduler.step()
        torch.cuda.synchronize()
        metrics = {
            "step": step,
            "loss": loss_sum / accumulation,
            "learning_rate": learning_rate,
            "tokens": tokens,
            "tasks": {
                kind: {"rows": len(losses), "loss": sum(losses) / len(losses)}
                for kind, losses in task_losses.items()
            },
            "tokens_per_second": tokens / (time.monotonic() - started),
            "peak_reserved_mib": torch.cuda.max_memory_reserved() / 1024**2,
        }
        if step % cadence == 0 or step == stop:
            model.eval()
            with torch.no_grad():
                total = count = 0
                for row in validation:
                    weight = sum(label != -100 for label in row["labels"])
                    total += forward(row).item() * weight
                    count += weight
            model.train()
            metrics["validation_loss"] = total / count
            if not torch.isfinite(torch.tensor(metrics["validation_loss"])):
                raise RuntimeError(f"Nonfinite validation loss at step {step}.")
            with tempfile.TemporaryDirectory(dir=args.output) as temporary:
                staging = Path(temporary) / "checkpoint"
                staging.mkdir()
                model.save_pretrained(staging / "adapter")
                torch.save(
                    {
                        "optimizer": optimizer.state_dict(),
                        "scheduler": scheduler.state_dict(),
                        "cpu_rng": torch.get_rng_state(),
                        "cuda_rng": torch.cuda.get_rng_state(),
                        "python_rng": random.getstate(),
                    },
                    staging / "training.pt",
                )
                (staging / "run.json").write_text(
                    json.dumps(
                        {
                            "identity": identity,
                            "step": step,
                            "metrics": metrics,
                        },
                        indent=2,
                    )
                    + "\n"
                )
                staging.rename(args.output / f"step-{step:06d}")
        print(json.dumps(metrics), flush=True)


if __name__ == "__main__":
    main()
