# PortalAI r91: model loading, aligned Chat controls and streaming progress

Chat has five model-size positions, including Qwen MoE and GLM 5.3 Flash. The
model, variant and loading selections synchronize immediately with main Settings;
the latest deliberate choice wins. At the default width, effort and model loading share one compact row. Loading
status sits beneath its selector on the right, beside the aligned Hands-free,
Mic, Hold, Stop and Send row. This matches the requested two-row arrangement.

Automatic chooses a fitting route. Fully loaded requires complete dedicated-GPU
or CPU/shared-memory residency. Stream experts requests a bounded native MoE GPU
cache, including when a full model would fit. Allow RAM offload keeps ordinary
GPU/CPU layer placement available. Unsupported routes are explained.

Slow-model acknowledgement is offered from either main tab and checked before
Send or Startup. Declining preserves drafts and attachments. Stale confirmations
cannot override newer selections; fresh RAM, VRAM, backend and storage admission
still run. Session acknowledgement is never saved as a permanent bypass.

The pinned engine can report actual prompt-prefill counts and rate. Chat now
displays that progress. Only increasing counts reset the idle timer; the total
response budget stays bounded. Smaller disk-streaming batches let the native
server process cancellation more frequently. No request or completed tool is
automatically replayed.

GLM streaming remains an experimental manual option. This Windows/RTX 3090 host
has only 32 GiB RAM, and its D drive becomes a substantial bottleneck. The cache
comparison in VALIDATION-r91.json is a short synthetic measurement, not a quality
benchmark or a guarantee of full-agent-chat performance. More occupied VRAM does
not necessarily make a 101 GiB model responsive. Normal PortalAI requests include
system/tool instructions in addition to the visible user message.

Full/Trial keep the Lucid abliterated model; Academic keeps the standard model.
Weights and native binaries are unchanged. The model selection rationale remains
in [r89](RELEASE-r89.md). Optional downloads go directly to the chosen drive and
existing weights are reused. No PolyStrata code or dependency is included.

Exit normally before updating. See [validation](VALIDATION-r91.json) and
[current downloads](CURRENT-DOWNLOADS.md). Linux/macOS source checks on Windows
do not establish physical Linux GPU, Radeon or Metal acceptance; that testing
remains part of the Aoostar handoff.
