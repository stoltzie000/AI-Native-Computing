# QACT group-size sweep — results

**Decision:** The screening run does not justify more custom QACT RTL. It found
small, model-dependent quality differences, with no group size winning on both
models. Preserve the current branch; treat group size as a software-evaluated
parameter and require a more representative workload before reopening hardware
work.

## Evidence

- Workflow: [run 46695734873](https://github.com/stoltzie000/AI-Native-Computing/actions/runs/46695734873), success; source commit `fdc104d8679290641b74208be7c0b9a4990314ce`.
- 128 identical generated prompts for each model; SHA-256-verified pretrained
  checkpoints and pinned model source. openTPU quantization source pinned at
  `d84db55712aba0d40811d7762cb052f05d55b7e5`.
- The aggregate JSON reports are `results/group_size_sweep_2026-12-01/mixer.json`
  and `results/group_size_sweep_2026-12-01/transformer.json`.
- The first workflow attempt failed on logits indexing before producing any
  measurement. The indexing fix is commit `fdc104d`; the successful run used
  that corrected source.

## Measurements

| Model | QACT group | Next-byte perplexity | Δ NLL vs FP32 | Forward KL (nats/token) | Argmax agreement | Activation relative RMSE | Logical payload | Metadata share |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| MicroMixer V87, FP32 | — | 7.288125 | 0 | — | — | — | — | — |
| MicroMixer V87 | 8 | 7.274027 | -0.001936 | 0.000224 | 99.3590% | 0.6659% | 50.463 MB | 13.636% |
| MicroMixer V87 | 16 | 7.290693 | +0.000352 | 0.000345 | 99.1186% | 0.8425% | 47.739 MB | 8.709% |
| MicroMixer V87 | 32 | 7.312565 | +0.003348 | 0.000387 | 99.1386% | 1.0189% | 47.560 MB | 5.953% |
| MicroT V88, FP32 | — | 24.704910 | 0 | — | — | — | — | — |
| MicroT V88 | 8 | 24.858762 | +0.006208 | 0.001277 | 95.8734% | 0.6380% | 15.974 MB | 13.846% |
| MicroT V88 | 16 | 24.620628 | -0.003417 | 0.001744 | 98.1771% | 0.7745% | 15.114 MB | 8.943% |
| MicroT V88 | 32 | 24.761154 | +0.002274 | 0.002171 | 97.9167% | 0.9143% | 16.712 MB | 5.882% |

The 8-element groups had the lowest activation reconstruction error on both
models, but improved next-byte perplexity on MicroMixer and worsened it on
MicroT. The 16-element choice had the lowest perplexity on MicroT and was near
the FP32 baseline on MicroMixer. The 32-element choice reduced metadata share,
but its padding made the total logical payload largest on MicroT. These are
small-model screening results, not proof of a general accuracy or performance
advantage.

## What this says about the project

This does not establish a novel QACT algorithm. The user implementation's
8-element offset behavior is covered by the pinned openTPU quantization
reference; this sweep checks whether a finer grouping is useful on the tested
models. It shows a parameter tradeoff worth retaining as an experiment, not a
reason to build another standalone QACT pipeline.

**Next gate:** Do not spend on an FPGA or expand the custom pipeline for this
idea. Only continue the group-size study if a target model and evaluation set
are selected; run the comparison through openTPU's model evaluator with the
same weights and task-quality metric. Reopen custom RTL only if that study
finds a repeatable quality/traffic benefit that its existing hardware does not
support.

## Limits

The two checkpoints are small byte-level TinyStories models, not frontier
LLMs. We quantized every hooked `nn.Linear` input while leaving weights in
FP32; this does not run the openTPU integer MXU, and does not measure FPGA/GPU
speed, energy, bursts, or physical traffic. Perplexity and token agreement are
screening metrics on a fixed generated prompt set, not broad task-quality
evidence. Logical payload counts use one byte per Q8 value, one byte per group
offset, and one FP32 scale per row; physical alignment is excluded.
