"""Measure QACT group-size tradeoffs on pinned pretrained models.

This is a software-only activation-quantization study. It quantizes every
nn.Linear input with openTPU's pinned MX fake-activation reference, then
measures activation reconstruction error, next-byte loss, logit drift, and
logical Q8/scale/offset payload. It does not model the MXU's integer MACs,
quantized weights, memory bursts, or physical performance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
import torch
import torch.nn.functional as F
from safetensors.torch import load_file

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "real_activation_audit"))
from activation_probe import SOURCES, UPSTREAM_SOURCE_COMMIT, construct_model, make_prompt, file_sha256
from opentpu import quant as upstream_quant


class QuantizeLinearInputs:
    """Apply reference QACT fake quantization immediately before each Linear."""

    def __init__(self, group_size: int):
        self.group_size = group_size
        self.handles = []
        self.elements = 0
        self.input_sse = 0.0
        self.signal_sse = 0.0
        self.max_abs_error = 0.0
        self.rows = 0
        self.calls = 0
        self.q8_bytes = 0
        self.offset_bytes = 0
        self.scale_bytes = 0

    def attach(self, model):
        if self.handles:
            raise RuntimeError("This quantizer is already attached")
        for name, module in model.named_modules():
            if not isinstance(module, torch.nn.Linear):
                continue
            def hook(_module, inputs, layer_name=name):
                if not inputs or not isinstance(inputs[0], torch.Tensor):
                    raise ValueError(f"Unexpected input at {layer_name}")
                x = inputs[0]
                if not x.is_floating_point() or not bool(torch.isfinite(x).all()):
                    raise ValueError(f"Nonfinite or non-floating activation at {layer_name}")
                shape = tuple(x.shape)
                width = shape[-1]
                source = np.ascontiguousarray(x.detach().cpu().numpy(), dtype=np.float32)
                padded_width = ((width + self.group_size - 1) // self.group_size) * self.group_size
                if padded_width != width:
                    source_padded = np.pad(source, [(0, 0)] * (source.ndim - 1) +
                                           [(0, padded_width - width)], mode="constant")
                else:
                    source_padded = source
                # Upstream's fake_act uses float64 for the reference model and
                # corrects near-tie rounding with its pinned FP32 quantizer.
                restored = upstream_quant.fake_act(
                    source_padded.astype(np.float64), D=4 * self.group_size,
                    g=self.group_size,
                )
                restored = np.asarray(restored, dtype=np.float32)[..., :width]
                error = source.astype(np.float64) - restored.astype(np.float64)
                self.elements += int(source.size)
                self.input_sse += float(np.square(error).sum(dtype=np.float64))
                self.signal_sse += float(np.square(source.astype(np.float64)).sum(dtype=np.float64))
                self.max_abs_error = max(self.max_abs_error, float(np.abs(error).max(initial=0.0)))
                rows = int(source.size // width)
                self.rows += rows
                self.calls += 1
                self.q8_bytes += rows * padded_width
                self.offset_bytes += rows * (padded_width // self.group_size)
                self.scale_bytes += rows * 4
                quantized = torch.from_numpy(restored).to(device=x.device, dtype=x.dtype)
                return (quantized, *inputs[1:])

            self.handles.append(module.register_forward_pre_hook(hook))
        if not self.handles:
            raise ValueError("No nn.Linear modules found")
        return self

    def close(self):
        for handle in self.handles:
            handle.remove()
        self.handles.clear()

    def report(self):
        if not self.elements:
            raise ValueError("No Linear activation inputs captured")
        payload = self.q8_bytes + self.offset_bytes + self.scale_bytes
        return {
            "group_size": self.group_size,
            "linear_calls": self.calls,
            "rows_quantized": self.rows,
            "activation_elements": self.elements,
            "activation_rmse": math.sqrt(self.input_sse / self.elements),
            "activation_relative_rmse": math.sqrt(self.input_sse / max(self.signal_sse, 1e-300)),
            "activation_max_abs_error": self.max_abs_error,
            "logical_q8_bytes": self.q8_bytes,
            "padded_q8_elements": self.q8_bytes,
            "padded_q8_elements_added": self.q8_bytes - self.elements,
            "logical_offset_bytes": self.offset_bytes,
            "logical_scale_bytes": self.scale_bytes,
            "logical_payload_bytes": payload,
            "logical_metadata_fraction": (self.offset_bytes + self.scale_bytes) / payload,
        }


def _metrics_add(total: dict, key: str, value: float):
    total[key] = total.get(key, 0.0) + float(value)


def analyze(kind: str, weight_path: Path, model_source: Path, groups: list[int], prompts: int) -> dict:
    expected = SOURCES[kind]
    digest = file_sha256(weight_path)
    if digest != expected["sha256"]:
        raise ValueError(f"Checkpoint SHA256 mismatch for {kind}: {digest}")
    if not 1 <= prompts <= 128:
        raise ValueError("Prompt count must be in 1..128")
    if not groups or any(g not in (8, 16, 32) for g in groups) or len(set(groups)) != len(groups):
        raise ValueError("Group sizes must be unique values from 8, 16, 32")
    if not model_source.is_dir():
        raise ValueError(f"Model source checkout does not exist: {model_source}")

    torch.manual_seed(271828)
    model = construct_model(kind)
    model.load_state_dict(load_file(str(weight_path), device="cpu"), strict=True)
    model.eval()
    results = {}
    monitors = {g: QuantizeLinearInputs(g) for g in groups}
    totals = {name: {"nll": 0.0, "tokens": 0, "kl": 0.0,
                     "argmax_matches": 0, "logit_abs_error": 0.0,
                     "logit_elements": 0, "positions": 0}
              for name in ["fp32", *(f"g{g}" for g in groups)]}
    try:
        with torch.inference_mode():
            for i in range(prompts):
                prompt_bytes, _ = make_prompt(i)
                tokens = torch.tensor(list(prompt_bytes), dtype=torch.long).unsqueeze(0)
                baseline_batch = model(tokens)[0]
                if baseline_batch.shape[:2] != tokens.shape:
                    raise ValueError(f"Unexpected FP32 logits shape for {kind}: {baseline_batch.shape}")
                baseline = baseline_batch[0].to(torch.float64)
                if not bool(torch.isfinite(baseline).all()):
                    raise ValueError(f"Nonfinite FP32 logits for {kind}, prompt {i}")
                target = tokens[0, 1:]
                base_row = totals["fp32"]
                _metrics_add(base_row, "nll", F.cross_entropy(
                    baseline[:-1], target, reduction="sum").item())
                base_row["tokens"] += int(target.numel())

                for group_size, monitor in monitors.items():
                    monitor.attach(model)
                    try:
                        logits_batch = model(tokens)[0]
                    finally:
                        monitor.close()
                    if logits_batch.shape[:2] != tokens.shape:
                        raise ValueError(
                            f"Unexpected logits shape for {kind}, group {group_size}: {logits_batch.shape}"
                        )
                    logits = logits_batch[0].to(torch.float64)
                    if not bool(torch.isfinite(logits).all()):
                        raise ValueError(f"Nonfinite logits for {kind}, prompt {i}, group {group_size}")
                    mode = f"g{group_size}"
                    row = totals[mode]
                    _metrics_add(row, "nll", F.cross_entropy(
                        logits[:-1], target, reduction="sum").item())
                    row["tokens"] += int(target.numel())
                    p_log = torch.log_softmax(baseline[:-1], dim=-1)
                    q_log = torch.log_softmax(logits[:-1], dim=-1)
                    p = p_log.exp()
                    _metrics_add(row, "kl", (p * (p_log - q_log)).sum().item())
                    row["argmax_matches"] += int(
                        (baseline[:-1].argmax(-1) == logits[:-1].argmax(-1)).sum().item())
                    row["positions"] += int(target.numel())
                    row["logit_abs_error"] += float((baseline[:-1] - logits[:-1]).abs().sum().item())
                    row["logit_elements"] += int(logits[:-1].numel())
    finally:
        for monitor in monitors.values():
            monitor.close()

    base_nll = totals["fp32"]["nll"] / totals["fp32"]["tokens"]
    results["fp32"] = {
        "next_byte_nll": base_nll,
        "next_byte_perplexity": math.exp(min(base_nll, 700.0)),
        "next_byte_nll_delta_vs_fp32": 0.0,
    }
    for group_size, monitor in monitors.items():
        name = f"g{group_size}"
        row = totals[name]
        nll = row["nll"] / row["tokens"]
        item = {
            "next_byte_nll": nll,
            "next_byte_perplexity": math.exp(min(nll, 700.0)),
            "next_byte_nll_delta_vs_fp32": nll - base_nll,
        }
        if monitor is not None:
            item.update(monitor.report())
            item["mean_forward_kl_fp32_to_mode_nats"] = row["kl"] / row["positions"]
            item["argmax_token_agreement"] = row["argmax_matches"] / row["positions"]
            item["mean_absolute_logit_error"] = row["logit_abs_error"] / row["logit_elements"]
        results[name] = item

    return {
        "schema": "qact-group-size-sweep-v1",
        "model_kind": kind,
        "model": expected["name"],
        "checkpoint_repo": expected["repo"],
        "checkpoint_sha256": digest,
        "upstream_source_commit": UPSTREAM_SOURCE_COMMIT,
        "qact_reference": "openTPU opentpu.quant.fake_act",
        "prompts": prompts,
        "prompt_corpus_sha256": hashlib.sha256(
            b"".join(make_prompt(i)[0] for i in range(prompts))
        ).hexdigest(),
        "group_sizes": groups,
        "results": results,
        "limitations": [
            "Tiny byte-level pretrained models and a fixed generated prompt set are not representative of current frontier LLMs.",
            "This isolates activation QACT; weights remain FP32 and no integer MXU execution is modeled.",
            "Payload counts are logical Q8 values, one FP32 scale per row, and one byte per offset; burst padding, DMA, cache reuse, and hardware timing are excluded.",
            "Next-byte perplexity and logit agreement are task proxies, not a broad language-quality evaluation.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=sorted(SOURCES), required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--model-source", type=Path, required=True,
                        help="root of the SHA-pinned MicroMixer-4 source checkout")
    parser.add_argument("--groups", type=int, nargs="+", default=[8, 16, 32])
    parser.add_argument("--prompts", type=int, default=128)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.model_source.resolve()))
    result = analyze(args.model, args.checkpoint, args.model_source, args.groups, args.prompts)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("QACT_GROUP_SWEEP " + json.dumps({
        "model": result["model"], "checkpoint_sha256": result["checkpoint_sha256"],
        "prompts": result["prompts"], "results": result["results"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
