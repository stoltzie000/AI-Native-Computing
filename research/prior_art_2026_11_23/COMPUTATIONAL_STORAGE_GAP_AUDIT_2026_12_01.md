# Computational-storage gap audit — 2026-12-01

## Decision

**Do not start another compute-near-storage hardware design yet.** The broad research direction—LLM inference near storage, KV-cache movement/offload, and storage-side acceleration—is already covered by substantial academic and industry work. The current user-owned research has not shown a distinct, measured advantage over that body of work. Its most defensible possible contribution is a reproducible, device-specific evaluation on the existing Windows/i5-9400F/Z390 host, but the nominated NoLoad target lacks public evidence for the complete host software path, accessible memory/programming interface, and stateful Qwen/KV behavior. Without those facts or access to a device, that evaluation cannot be executed.

This is a stop on new custom hardware work, not a claim that every possible novelty has been disproven.

## What the public work already covers

| Area | Existing work found | Consequence for this project |
|---|---|---|
| LLM inference on computational storage | INF² implements attention-near-storage, delayed KV writeback, and cooperative caching on a real CSD system, reporting up to 3.46× throughput against its evaluated baselines. | “Move attention/KV work to storage-side compute” is already a published direction. A new design needs a workload or measured result beyond this formulation. |
| Storage tiers for KV state | KVStream (2026 preprint) schedules prefix-KV reads across storage tiers and evaluates with LMCache, multiple models/datasets, and up to 128 GPUs. Other KV-tiering and NVMe/CXL work also exists. | KV offload, cache placement, and tier scheduling are crowded topics. Generic KV management is not a sufficient novelty claim. |
| A complete small accelerator stack | openTPU provides a public RTL/software/model stack and has measured board results. The recent QACT group-size screen against its quantization flow did not produce a group size that won across both tested tiny models. | Standalone QACT is not the next justified hardware task; the tested tradeoff did not establish a robust advantage. |
| Commercial storage-side AI compute | Phison’s November 17, 2026 SC26 announcement describes an integrated NPU, 64 GB memory, and 130 GB/s memory bandwidth, with PyTorch, vLLM, OpenVINO, and llama.cpp support claimed. | This directly overlaps the broad “AI compute inside storage” direction. The announcement does not provide an accessible evaluation target or public performance results adequate for an independent comparison. |

## What may still be useful

A **bounded adoption/measurement study** could add value if a real device becomes accessible: compare one precisely specified Qwen workload on the existing host using the host-memory baseline and a named storage-compute target; record TTFT, decode rate, throughput, quality, host/device memory, bytes moved, power if instrumented, and failure/recovery behavior. Keep the comparison to one model, context, batch/concurrency, runtime versions, and prompt set. This would be a system-specific evidence contribution, not a claim to have invented computational storage or KV offload.

Today, neither public NoLoad documentation nor Phison’s announcement supplies enough to choose and execute that target. The next evidence gate is therefore **existing vendor SDK/host-software/memory documentation or access to an evaluation device**. Until then, keep the storage architecture symbolic and do not spend time on more RTL, board selection, or procurement.

## Novelty and influence assessment

- The concepts reviewed here substantially overlap independently published work; the current evidence does not support calling the broad architecture novel.
- This audit found no evidence that other projects are following the user’s work. Similarity alone does not establish influence or copying.
- The most plausible differentiator is a carefully bounded evaluation on the user’s specific constrained host and a device that others have not measured under the same workload. That remains a prospective contribution, not a result.

## Search boundary

This was a targeted public-web and primary-source search, not a literal census of the entire internet. It prioritized papers, project repositories, vendor pages, and official announcements using the queries/topics computational storage LLM inference, near-storage attention, KV-cache storage/offload, CXL/NVMe tiers, openTPU, NoLoad, and Phison SC26. Search indexes and unpublished, private, non-English, or newly posted work can be missed. No novelty or influence conclusion should be read as exhaustive proof.

## Sources

- Hongsun Jang et al., **INF²: High-Throughput Generative Inference of Large Language Models using Near-Storage Processing**, arXiv, 2025: https://arxiv.org/abs/2502.09921
- **KVStream: Adaptive Parallel Storage Management for KV Caching in Large-Scale LLM Serving**, arXiv, 2026: https://arxiv.org/abs/2610.31827
- FeSens, **openTPU** repository: https://github.com/FeSens/openTPU
- Phison Electronics, **SC26: Phison Unveils Three Next-Generation Storage Innovations for the New Compute Era**, November 17, 2026: https://www.phison.com/ja/sc26-phison-unveils-three-next-generation-storage-innovations-for-the-new-compute-era/
- Eideticom, **How NoLoad works**: https://www.eideticom.com/technology
- BittWare, **NoLoad Transparent Compression**: https://www.bittware-molex.com/products/eideticom-noload-transparent-compression/
- BittWare, **Query Processing Unit partner page**: https://www.bittware-molex.com/ja/partners/eideticom-query-processing-unit/

Accessed December 1, 2026. Vendor capability statements are attributed as claims; they are not treated as independently measured results.
