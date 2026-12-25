"""Run one QLoRA training step and an adapter save/reload on a frozen row."""

import argparse
import json
import time
from importlib.metadata import version
from pathlib import Path

MODEL = "Qwen/Qwen3.5-4B"
REVISION = "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    import torch
    from peft import (
        LoraConfig,
        PeftModel,
        get_peft_model,
        get_peft_model_state_dict,
        prepare_model_for_kbit_training,
    )
    from transformers import (
        AutoModelForImageTextToText,
        AutoTokenizer,
        BitsAndBytesConfig,
    )

    if not torch.cuda.is_available():
        raise RuntimeError("The smoke test requires CUDA.")
    args.output.mkdir(parents=True, exist_ok=False)
    torch.manual_seed(42)
    torch.cuda.reset_peak_memory_stats()
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    with args.training_file.open(encoding="utf-8") as stream:
        rows = [json.loads(line)["messages"] for line in stream]
    # Exercise the complete shortest target using a short smoke-only instruction.
    # This reduces fallback attention memory without truncating an assistant label.
    row = min(rows, key=lambda item: len(item[-1]["content"]))
    messages = [{"role": "system", "content": "Return only scene DSL."}, *row[1:]]
    full = tokenizer.apply_chat_template(
        messages, tokenize=False, enable_thinking=False
    )
    answer = messages[-1]["content"]
    assistant_header = full.rindex("<|im_start|>assistant")
    answer_start = full.index(answer, assistant_header)
    encoding = tokenizer(
        full, add_special_tokens=False, return_offsets_mapping=True, return_tensors="pt"
    )
    inputs = encoding["input_ids"].to("cuda")
    if not 1 <= inputs.size(1) <= 2048:
        raise RuntimeError("Smoke row length is outside 1–2048 tokens.")
    labels = inputs.clone()
    labels[encoding["offset_mapping"][:, :, 0].to("cuda") < answer_start] = -100

    base = AutoModelForImageTextToText.from_pretrained(
        MODEL,
        revision=REVISION,
        device_map={"": 0},
        dtype=dtype,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=dtype,
        ),
    )
    base.config.use_cache = False
    model = get_peft_model(
        prepare_model_for_kbit_training(
            base, gradient_checkpointing_kwargs={"use_reentrant": False}
        ),
        LoraConfig(
            r=8,
            lora_alpha=16,
            target_modules=r".*language_model.*\.(q_proj|v_proj)",
            bias="none",
        ),
    )
    model.train()
    if not model.is_gradient_checkpointing:
        raise RuntimeError("Gradient checkpointing must be active for the smoke test.")
    parameters = [
        parameter for parameter in model.parameters() if parameter.requires_grad
    ]
    if not parameters or any(
        "visual" in name for name, p in model.named_parameters() if p.requires_grad
    ):
        raise RuntimeError(
            "Expected trainable language adapters and a frozen visual encoder."
        )
    optimizer = torch.optim.AdamW(parameters, lr=1e-4)
    torch.cuda.synchronize()
    started = time.monotonic()
    loss = model(input_ids=inputs, labels=labels, use_cache=False).loss
    if not torch.isfinite(loss):
        raise RuntimeError("Training loss is nonfinite.")
    loss.backward()
    if not any(p.grad is not None and torch.any(p.grad != 0) for p in parameters):
        raise RuntimeError("No nonzero adapter gradient.")
    optimizer.step()
    torch.cuda.synchronize()
    elapsed = time.monotonic() - started

    adapter = args.output / "adapter"
    model.save_pretrained(adapter)
    expected = {
        key: value.detach().cpu().clone()
        for key, value in get_peft_model_state_dict(model).items()
    }
    reloaded = PeftModel.from_pretrained(model.unload(), adapter)
    actual = get_peft_model_state_dict(reloaded)
    assert expected.keys() == actual.keys()
    assert all(
        torch.equal(tensor, actual[key].detach().cpu())
        for key, tensor in expected.items()
    )
    report = {
        "checkpoint": MODEL,
        "revision": REVISION,
        "gpu": torch.cuda.get_device_name(),
        "cuda": torch.version.cuda,
        "dtype": str(dtype),
        "versions": {
            name: version(name)
            for name in ("torch", "transformers", "peft", "bitsandbytes")
        },
        "loss": float(loss.detach()),
        "tokens": inputs.size(1),
        "supervised_tokens": int((labels != -100).sum()),
        "step_seconds": elapsed,
        "tokens_per_second": inputs.size(1) / elapsed,
        "peak_allocated_mib": torch.cuda.max_memory_allocated() / (1024**2),
        "peak_reserved_mib": torch.cuda.max_memory_reserved() / (1024**2),
        "saved_adapter_tensors_verified": len(expected),
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
