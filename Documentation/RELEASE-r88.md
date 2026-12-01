# PortalAI r88: independent native streaming

PortalAI can keep supported mixture-of-experts model weights in a bounded GPU cache, backed by RAM and the original mapped GGUF files. The cache and slot policy are PortalAI implementations. They do not use PolyStrata code, executables, packages or licensing. The engine uses separately licensed llama.cpp/ggml loaders and math kernels; all notices are retained.

Hardware is checked on launch and before loading. Automatic placement prefers full residency when it fits. Settings and Chat share the memory preference, effort and model selection. Slow manual profiles show warnings; missing memory, incomplete models and unsupported backends remain hard limits. GPU leases, Stop and restoration use the existing ownership controls.

The optional downloads are Qwen 3.6 35B-A3B Q3 (16.6 GB) and GLM 5.3 Flash IQ2 (101.8 GB across four shards), with separate native runtime packages. The installer stores verified downloads on the destination drive without creating a converted second model. Model terms require review. GLM is experimental and excluded from automatic selection.

On an i9-12900KF, 32 GiB RAM and RTX 3090, one deterministic Qwen prompt had identical output and selected-token log probabilities with resident weights and a 4 GiB cache on CUDA and Vulkan. GLM's eight-token sample decoded at about 0.17 tokens/second on CUDA, with 142 seconds for a 19-token prompt. This does not establish long-answer quality or practical interactive performance. A 4090 still has a RAM/storage bottleneck for a 102 GB model. CPU-only small models remain useful; large integrated-GPU models share system RAM and may be slow.

Windows x64 supports compatible CUDA/Vulkan/CPU backends. Native packages also cover Ubuntu 24.04-class x64 Linux and macOS 13+ Intel/Apple silicon. CI build/smoke evidence is separate from physical GPU inference testing: Radeon, Linux GPU and Metal inference still need acceptance on those devices. Each OS needs its own application setup, host drivers and a writable compatible filesystem. Academic standard-only and Trial/account policies remain intact.

See [measured validation](VALIDATION-r88.json), [native source](../NativeStreamingSources/README.txt), and [current downloads](CURRENT-DOWNLOADS.md).
