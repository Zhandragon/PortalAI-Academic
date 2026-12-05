# Online installer structure

r94 separates a small recipient kit from verified preparation downloads. The kit
contains first-party loader code, application/edition overlays, configuration and
inventories. It carries no Python environment or model weights. The prepared
native installer still performs destination checks, component selection, model
license review, configuration, readback and guarded application updates.

`Bootstrap.cs` obtains a size/SHA-256-pinned Python archive. The native Windows UI
uses `BootstrapRuntime.cs` to reuse that verified archive or obtain it separately.
`build.py` can explicitly embed it for a separate offline build; online builds
default to an external bootstrap. No system Python installation is changed.

`prepare.py` verifies the kit and immutable shared baseline, applies the overlay,
and checks the complete resulting application inventory. `json_patch.py` encodes
repeated metadata as data-only deltas. Both base and reconstructed target bytes
are SHA-256 checked. Deltas cannot execute commands or choose filesystem paths.
Preparation refuses an existing output and retains failed work for review. Brief
Windows publication locks get a bounded retry without replacing another folder.

The current shared dependency baseline is `v2026.12.04-Desktop-r93`. Keep that
release's pinned Academic archives available: later application-only updates can
reuse them, including cached downloads. New dependency bytes should be published
as separately pinned shared components, not copied into every edition's kit.
Projection/Home Assistant is one such optional component; model weights remain
separate publisher downloads.

Build the application reference archives with the normal platform builders.
`tools/build_streaming_payhip.py` accepts `--inputs`, `--output`, `--bootstrap`,
`--shared-inputs`, `--shared-version` and `--edition`. Its output is the initial
working kit before metadata minimization and final suite/model configuration.
Trial generation derives its reviewed policy overlay from the Full working kit.
Final kit inventories and Windows bootstrap hash constants must be regenerated
after every file change. Reconstruct every final platform inventory before release.

The final manifests and readable overlays are supplied in the corresponding
source ZIP. `tools/minimal-online-release.json` pins the current published kits;
`tools/verify_minimal_release_ci.py` independently downloads, verifies and
reconstructs them without installing applications or launching models.
