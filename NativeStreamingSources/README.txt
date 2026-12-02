PortalAI independent native expert streaming v2 (experimental opt-in)

Generation 2 ships beside the previous runtime, disabled until explicitly
enabled in PortalAI. Limited Windows model checks are documented separately; broad quality and performance acceptance remains pending.
Compilation and bounded-policy tests are not hardware inference acceptance.

The bounded cache and its slot policy in this directory were written independently
for PortalAI. They do not include, translate, invoke or depend on Maya/PolyStrata code,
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
- Decode may split selected experts between bounded CPU banks and the GPU;
  disjoint skip masks and an exact join retain every selected expert.
- The managed RAM cache has a strict byte ceiling and immutable pinned readers.
- One bounded read-ahead worker predicts next-layer RAM reads; GPU transfer
  buffers are event-fenced and reused only after the backend releases them.
- GPU capacity follows prior model/device demand at the next launch; active
  graph tensor shapes never change. RAM allocation follows current demand.
- The pinned foundation already contains GLM NextN/MTP and target verification.
  PortalAI's planner budgets it separately and uses the existing model weights.
- GPU cache capacity is planned after dense weights, context, staging and reserves.

This is exact expert selection, not expert dropping or a claim of unlimited memory.
The operating system also supplies file-backed page caching. A cold USB-drive miss can
be very slow. GPU drivers and compatible operating systems remain host requirements.

Build on the target platform:
  python NativeStreamingSources/build_portable.py --work /destination/build

Then assemble the portable support files without loading a model:
  python NativeStreamingSources/finalize_package.py RAW_PACKAGE.zip --work /destination/package
runtime_support.json pins the previously distributed CRT/OpenMP files and
CUDA runtime DLLs and NVIDIA notices. The final package retains the newly compiled core and plugins.

OpenSSL and CURL are disabled in the native local server so it does not depend
on TLS libraries from the build host. PortalAI connects to its loopback HTTP API.

The Python program is build tooling only; recipients use portable native binaries.
For Windows, compile the pinned core with GGML_BACKEND_DL=ON, GGML_NATIVE=OFF and
GGML_CUDA=OFF, then add only the matching pinned CUDA/Vulkan math plugins and their
redistributable dependencies. The PortalAI core replaces the upstream core, not
the GPU math plugins. Include all runtime, project and upstream license notices.

CPU-routed experts use an immutable zero-weight GPU slot. GPU kernels are never
given the CPU kernel's negative-ID skip marker. That extra slot is included in
the admitted cache budget. The expert-contract executable checks zero and real
quantized expert results against CPU arithmetic on every available backend.

Prompt and MTP batches larger than the persistent bank still use the cache.
The callback retains a bounded subset, copies resident experts device-to-device
into the scheduler's existing staging allocation, and uploads every remaining
selected expert through the bounded host cache/transfer lanes. The callback
gathers strided top-k router IDs and preserves quantized-kernel padding. Its
device/host copy counters distinguish this path from single-token slot lookup.

Validation for v2 covers deterministic/randomized slot and byte-budget tests,
immutable-reader eviction fences, concurrent prefetch/demand and read failure
recovery, target-platform compilation and the above arithmetic contract. See
Documentation/LIVE-TESTS-r92.txt for the dated physical test results and limits.
Physical CUDA/Vulkan/Metal
resident-versus-cache output/log-probability comparisons, MTP rejection/state
recovery, full PortalAI chat/tool/cancellation and cold/warm benchmarks remain
required before marking this generation validated. Earlier v1 results do not
establish v2 equivalence. Build receipts distinguish backend arithmetic tests
from full-model physical inference; CI alone does not establish the latter.

Only architectures admitted by the accompanying experimental manifest are
enabled. Separate input/weight scales are not supported. CPU sharing is limited
to unweighted-input single-token decode; other graph shapes use the GPU route.
See ApplicationSources/Windows/PortalAI/Documentation/Streaming_v2_r92.txt for
controls, disable/uninstall/rollback and the pending acceptance procedure.
