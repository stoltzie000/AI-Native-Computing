# QACT activation group-size sweep

This experiment checks whether the existing 8-element QACT offset group has a
measurable quality advantage over coarser groups before more custom RTL work.
It runs the same 128 fixed byte-level prompts through two previously audited,
SHA-256-pinned TinyStories models. Each run leaves model weights in FP32 and
applies the pinned openTPU `quant.fake_act` reference to every hooked
`nn.Linear` input. The reference FP32 run uses the same model, checkpoint, and
prompt sequence.

## Compared choices

| Group size | Meaning for a 64-value row | Logical payload for that row |
| ---: | --- | ---: |
| 8 | Current G1.3 stream setting | 64 Q8 + 8 offset + 4 scale = 76 bytes |
| 16 | Intermediate setting | 64 Q8 + 4 offset + 4 scale = 72 bytes |
| 32 | openTPU's documented QACT default when D=128 (D/4) | 64 Q8 + 2 offset + 4 scale = 70 bytes |

Rows whose feature width is not divisible by a group are zero-padded to the
next group boundary for quantization. The report counts those padded Q8 bytes
and final-group offsets. Scale bytes are one FP32 scale per row. Payload
counts do not include burst alignment, DMA effects, cache reuse, or other
hardware traffic.

## Measures

- Activation reconstruction RMSE, relative RMSE, and maximum absolute error.
- Next-byte cross-entropy/perplexity on the fixed prompt bytes.
- Mean forward KL divergence from the FP32 logits, argmax agreement, and mean
  absolute logit error.
- Logical Q8, offset, scale, and total payload bytes observed at hooked
  `nn.Linear` inputs.

## Reproduction

The workflow pins openTPU at `d84db55712aba0d40811d7762cb052f05d55b7e5`, pins
the model source at `8300d64843dd9e0baa9270600632c25e5aa15dc5`, verifies both
checkpoint hashes, and saves JSON reports as a GitHub Actions artifact. No
checkpoint or model source is committed to this repository.

```sh
PYTHONPATH=/path/to/MicroMixer-4:/path/to/openTPU \
python experiments/g13_qact_offset/group_size_sweep.py \
  --model transformer \
  --model-source /path/to/MicroMixer-4 \
  --checkpoint /path/to/epoch_2.safetensors \
  --groups 8 16 32 --prompts 128 \
  --output /path/to/report.json
```

This is a low-cost screening experiment, not a frontier-model benchmark or a
full openTPU MXU execution. It isolates activation quantization with FP32
weights; it does not establish model-quality parity, speed, energy, or FPGA
advantage for a production workload. A useful signal would justify a larger,
representative model study before RTL changes.
