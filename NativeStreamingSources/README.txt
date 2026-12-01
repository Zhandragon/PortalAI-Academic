PortalAI independent native expert streaming

The bounded cache and its slot policy in this directory were written independently
for PortalAI. They do not include, translate, invoke or depend on PolyStrata code,
executables, Python packages or licensing. Ordinary llama.cpp/ggml tensor math,
model loaders, backend APIs and the HTTP server remain upstream dependencies.

apply_to_upstream.py checks the exact commit in upstream.json before replacing
llama.cpp's cache implementation with portalai-expert-cache.cpp. It also inserts
one placement hook into expert matrix operations. The upstream cache implementation
is excluded from the build. All changes and build inputs are available here.

Execution:
- The original GGUF files are memory mapped; no second converted model is created.
- Each supported expert layer has a bounded GPU bank and an independent LRU map.
- All experts selected for the current computation are pinned before eviction.
- A miss uploads the exact original quantized expert bytes into a reusable slot.
- Large prompt batches use native selected-expert copying on the admitted GPU.
- CPU inference and ordinary dense GPU/RAM layer offload use the native engine.
- GPU cache capacity is planned after dense weights, context, staging and reserves.

This is exact expert selection, not expert dropping or a claim of unlimited memory.
The operating system supplies file-backed RAM caching. A cold USB-drive miss can
be very slow. GPU drivers and compatible operating systems remain host requirements.

Build on the target platform:
  python NativeStreamingSources/build_portable.py --work /destination/build

The Python program is build tooling only; recipients use portable native binaries.
For Windows, compile the pinned core with GGML_BACKEND_DL=ON, GGML_NATIVE=OFF and
GGML_CUDA=OFF, then add only the matching pinned CUDA/Vulkan math plugins and their
redistributable dependencies. The PortalAI core replaces the upstream core, not
the GPU math plugins. Include all runtime, project and upstream license notices.

Validation includes deterministic and randomized slot tests, actual CUDA/Vulkan
resident-versus-cache output/log-probability comparisons, HTTP streaming/tool
output/cancellation, native GUI-worker handoff, exact command restoration, model
switching, watchdog recovery and owned Stop. Platform build receipts distinguish
compiler/runtime smoke checks from physical GPU inference tests.

Only architectures admitted by the accompanying runtime manifest are enabled for
expert streaming. Separate input/weight scale tensors and CPU-share expert routing
are not supported by this adapter. Add an adapter and acceptance tests before
extending those interfaces. Dense GGUF support is governed by the native loader.
