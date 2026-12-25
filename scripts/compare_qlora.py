"""Generate paired base and adapter outputs on held-out manifests."""

import argparse
import fcntl
import json
import time
from contextlib import nullcontext
from pathlib import Path

from prepare_training_data import digest
from qlora_smoke import MODEL, REVISION


def compare(args):
    import torch
    from peft import PeftModel
    from transformers import (
        AutoModelForImageTextToText,
        AutoTokenizer,
        BitsAndBytesConfig,
    )

    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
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
    model = PeftModel.from_pretrained(base, args.adapter).eval()
    eos = base.generation_config.eos_token_id
    stop_ids = {eos} if isinstance(eos, int) else set(eos or [])
    system_bytes = args.system_prompt.read_bytes()
    system = system_bytes.decode()
    args.output.mkdir(parents=True, exist_ok=False)
    cases = {}
    for manifest in args.manifest:
        data = manifest.read_bytes()
        for case in json.loads(data)["cases"]:
            identifier = case["id"]
            if identifier in cases:
                raise ValueError(f"Duplicate benchmark case {identifier}.")
            cases[identifier] = (case, digest(data))
    identifiers = args.case or list(cases)
    run = {
        "model": MODEL,
        "revision": REVISION,
        "system_sha256": digest(system_bytes),
        "adapter_sha256": digest(
            (args.adapter / "adapter_model.safetensors").read_bytes()
        ),
        "max_new_tokens": args.max_new_tokens,
        "decoding": "greedy",
    }
    (args.output / "run.json").write_text(json.dumps(run, indent=2) + "\n")
    for identifier in identifiers:
        case, manifest_hash = cases[identifier]
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": case["prompt"]},
        ]
        inputs = tokenizer.apply_chat_template(
            messages,
            add_generation_prompt=True,
            enable_thinking=False,
            tokenize=True,
            return_tensors="pt",
            return_dict=True,
        ).to("cuda")
        results = {}
        for variant in ("base", "adapter"):
            torch.cuda.synchronize()
            started = time.monotonic()
            mode = model.disable_adapter() if variant == "base" else nullcontext()
            with torch.inference_mode(), mode:
                output = model.generate(
                    **inputs, do_sample=False, max_new_tokens=args.max_new_tokens
                )
            generated = output[0, inputs["input_ids"].shape[1] :]
            torch.cuda.synchronize()
            result = {
                "content": tokenizer.decode(generated, skip_special_tokens=True),
                "tokens": len(generated),
                "completed": generated[-1].item() in stop_ids,
                "elapsed_seconds": round(time.monotonic() - started, 3),
            }
            results[variant] = result
        (args.output / f"{identifier}.json").write_text(
            json.dumps(
                {
                    "case": case,
                    "benchmark_sha256": manifest_hash,
                    "results": results,
                },
                indent=2,
            )
            + "\n"
        )
        print(
            json.dumps(
                {
                    "case": identifier,
                    "tokens": {key: value["tokens"] for key, value in results.items()},
                }
            ),
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("adapter", "system-prompt", "gpu-lock", "output"):
        parser.add_argument(f"--{key}", required=True, type=Path)
    parser.add_argument("--manifest", required=True, action="append", type=Path)
    parser.add_argument("--case", action="append")
    parser.add_argument("--max-new-tokens", type=int, default=1024)
    args = parser.parse_args()
    with args.gpu_lock.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        compare(args)


if __name__ == "__main__":
    main()
