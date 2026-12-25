"""Verify a frozen release and prepare assistant-only Qwen token labels."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from qlora_smoke import MODEL, REVISION


def digest(data):
    return sha256(data).hexdigest()


def encode_row(tokenizer, messages, limit):
    if [message["role"] for message in messages] != ["system", "user", "assistant"]:
        raise ValueError("Expected one system, user, and assistant turn.")
    if any(
        token in row["content"]
        for row in messages
        for token in tokenizer.all_special_tokens
    ):
        raise ValueError("Raw messages cannot contain template control tokens.")
    full = tokenizer.apply_chat_template(
        messages, tokenize=False, enable_thinking=False
    )
    # The pinned Qwen template strips outer whitespace from assistant turns.
    # Frozen artifact checksums still cover the original source bytes.
    assistant = messages[-1]["content"].strip()
    if not assistant:
        raise ValueError("The assistant target is empty.")
    header = full.rindex("<|im_start|>assistant")
    start = full.index(assistant, header)
    end = start + len(assistant)
    enc = tokenizer(full, add_special_tokens=False, return_offsets_mapping=True)
    ids = enc["input_ids"]
    if len(ids) > limit:
        raise ValueError(f"Example has {len(ids)} tokens and exceeds {limit}.")
    offsets = enc["offset_mapping"]
    end_token = next(
        index
        for index, ((left, _), token) in enumerate(zip(offsets, ids, strict=True))
        if left >= end and token == tokenizer.eos_token_id
    )
    labels = [
        token
        if (left >= start and right <= end and left < right) or index == end_token
        else -100
        for index, ((left, right), token) in enumerate(zip(offsets, ids, strict=True))
    ]
    supervised = [label for label in labels[:end_token] if label != -100]
    if tokenizer.decode(supervised, clean_up_tokenization_spaces=False) != assistant:
        raise ValueError(
            "The assistant tokens do not preserve the complete DSL target."
        )
    return {"input_ids": ids[: end_token + 1], "labels": labels[: end_token + 1]}


def prepare(release, benchmark_path, tokenizer, limit):
    expected = dict(
        (name, checksum)
        for checksum, name in (
            line.split("  ", 1)
            for line in (release / "SHA256SUMS").read_text().splitlines()
        )
    )
    files = {}
    for name in ("train.jsonl", "manifest.json", "audit.json"):
        data = (release / name).read_bytes()
        if digest(data) != expected.get(name):
            raise ValueError(f"Frozen checksum mismatch for {name}.")
        files[name] = data
    manifest = json.loads(files["manifest.json"])
    audit = json.loads(files["audit.json"])
    benchmark = benchmark_path.read_bytes()
    if digest(benchmark) != audit["benchmark_sha256"]:
        raise ValueError("The benchmark manifest differs from the release audit.")
    holdout = json.loads(benchmark)["cases"]
    families = {case["family"] for case in holdout}
    prompts = {" ".join(case["prompt"].casefold().split()) for case in holdout}
    seen = set()
    outputs = []
    for number, (entry, line) in enumerate(
        zip(manifest["assets"], files["train.jsonl"].splitlines(), strict=True), 1
    ):
        messages = json.loads(line)["messages"]
        asset = entry["asset_id"]
        prompt = messages[1]["content"]
        answer = messages[2]["content"]
        if (
            asset in seen
            or entry["row"] != number
            or entry["split"] != "train"
            or entry["family"] in families
            or " ".join(prompt.casefold().split()) in prompts
        ):
            raise ValueError(f"Release row or split conflict for {asset}.")
        seen.add(asset)
        for name, value, checksum in (
            ("system prompt", messages[0]["content"], manifest["system_prompt_sha256"]),
            ("prompt", prompt, entry["artifact_checksums"]["prompt.txt"]["sha256"]),
            (
                "assistant DSL",
                answer,
                entry["artifact_checksums"]["model.dsl"]["sha256"],
            ),
        ):
            if digest(value.encode()) != checksum:
                raise ValueError(f"Frozen {name} mismatch for {asset}.")
        try:
            outputs.append(
                {"asset_id": asset, **encode_row(tokenizer, messages, limit)}
            )
        except (ValueError, StopIteration) as error:
            raise ValueError(f"Could not tokenize {asset}: {error}") from error
    if not outputs or len(outputs) != audit["retained"]:
        raise ValueError("Release count differs from the audit.")
    return outputs


def main():
    from transformers import AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("release", "benchmark", "output"):
        parser.add_argument(f"--{flag}", type=Path, required=True)
    parser.add_argument("--max-tokens", type=int, default=4096)
    args = parser.parse_args()
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    outputs = prepare(args.release, args.benchmark, tokenizer, args.max_tokens)
    with args.output.open("x", encoding="utf-8") as stream:
        for row in outputs:
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
    lengths = [len(row["input_ids"]) for row in outputs]
    counts = [sum(label != -100 for label in row["labels"]) for row in outputs]
    print(
        json.dumps(
            {
                "rows": len(outputs),
                "token_lengths": [min(lengths), max(lengths)],
                "supervised_token_counts": [min(counts), max(counts)],
                "revision": REVISION,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
