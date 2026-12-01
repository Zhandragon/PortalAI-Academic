# PortalAI r89: GLM variants by edition

Full and its Trial now offer the merged Lucid abliterated GLM-5.3-Flash UD-Q2_K_XL, totaling 101.25 GiB across four GGUF shards. Academic retains the standard upstream IQ2 model, totaling 94.85 GiB. The installer download hashes and publisher revisions are pinned separately for each edition.

Chat, Settings and Installed show the correct variant. Saved GLM selections resolve to the edition's replacement only when its complete model is installed. Changing a GLM variant requires its matching GLM counterpart; it no longer silently switches to Qwen. Installed size includes every shard, and incomplete split models remain unavailable.

The selected Full variant has documented low-refusal results, restrained edits and a merged format that fits the portable drives. No common independent benchmark establishes an absolute winner for both refusal rate and general capability. Publisher Q8 measurements do not prove Q2 quality or unchanged intelligence. See the [selection rationale and primary sources](GLM-VARIANT-SELECTION-r89.json).

The independent native streaming engine from r88 is unchanged. Automatic placement, fresh hardware scans, shared Chat/Settings controls, GPU ownership and memory limits remain active. GLM stays experimental and manual-only. An override can accept a slow supported route; it cannot manufacture missing RAM, VRAM or backend support.

Weights download directly to the chosen drive and are reused in place. Installers include catalogs and optional runtime downloads, not another 100 GiB model copy. Full and Academic preserve their existing account, license and edition boundaries. Exit PortalAI normally before a guarded update.

See [r89 validation](VALIDATION-r89.json), [r88 native-streaming measurements](VALIDATION-r88.json), and [current downloads](CURRENT-DOWNLOADS.md). Radeon, Linux GPU and Metal inference must still be accepted on those physical devices; cross-platform source tests and native build probes are separate evidence.
