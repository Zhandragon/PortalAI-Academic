# PortalAI second source pass — December 5, 2026

Confirmed UI stalls, stale controls and broken references were fixed in the local Full and Academic source branches. Changes cover Windows, Linux and Mac source variants, preserving their platform differences. This is source work, not a published release: drives, installers and storefronts were not changed by this pass.

## Logic, syntax, efficiency and broken references

- Hardware preview requests made during an existing scan were silently discarded. They now coalesce into one subsequent scan using the latest controls; older results remain invalidated.
- Changing the edited weight profile did not invalidate Chat's cached hardware-fit preview. The profile now participates in the selection signature.
- Several Unix science routes referenced an unimported sys module. Missing imports were restored; regression checks reach the intended missing-asset diagnostic without loading a model.
- Unix GUI variants tried to configure a nonexistent exit_menu and swallowed the exception. Those dead references were removed; active Exit controls remain.
- The legacy chat error callback captured an exception variable after Python had cleared it. Worker results now cross a plain-data queue, with all Tk changes on the main thread. A busy guard preserves a second draft instead of allowing concurrent mutation of the shared conversation.
- The static scan and remaining third-party warnings are documented separately in STATIC-TRIAGE.md. No broad deletion of dynamic imports or bundled dependencies was performed.

## UI lag and control hooks

The experimental streaming editor previously read settings on Tk every 750 ms and ran enable/uninstall checks synchronously. File access and runtime checks now run in an ordered worker. Settings and Chat views synchronize through saved policy; stale poll results cannot undo newer local edits. Controls show loading/saving state, errors restore saved choices, missing drives retain choices and retry, and closing does not wait for removable storage. Runtime checksum/process/uninstall safeguards still belong to the manager and were retained.

In a synthetic 250 ms storage-delay reproduction, the old editor blocked opening for 0.266 seconds. The new regression requires opening within 0.15 seconds and checks that a scheduled Tk heartbeat runs while storage remains busy. It passes in all six variants. This is a controlled responsiveness check, not a claim that every real drive read is now faster.

On Windows, weight-profile catalog scanning moved from periodic GUI refresh into the existing status worker. The GUI consumes its precomputed result and retains the existing policy-sample timestamp guard.

Help filtering redrew the complete topic canvas after each inserted item: 69 full redraws in the reproduced baseline. It now replaces the list and selection with one redraw. Existing guided-tour responsiveness/style-cache tests also pass; no tour implementation changes were necessary in this pass.

## Deprecation and documentation

Chat effort details now derive the six positions from the actual selection catalog instead of describing only five. The Help panel has a current Expert streaming topic covering both entry points, shared settings, memory gates, cache/read-ahead/CPU share, separate prefill, GLM MTP, next-launch application, and previous-engine/uninstall behavior. The old r90 loading document is retained with a historical notice and direction to current Help.

## Removed workflow guidance and capability

Source comparison found the important workflow rules retained in their relevant tool guidance or runtime controls. The six sampled menus expose identical schemas. Paired 4B checks preserved file-tool discovery, continuation after a receipt, text research, existing-image research, format repair and dedicated media help. No further prompt deletion or task-specific restoration was made. See GUIDANCE-CAPABILITY.md for the rule-by-rule mapping, corrected test-fixture issue and model limitations.

## Validation and light model performance

The affected UI/hardware/streaming/startup/harness suites reported 1,094 cases: **1,068 passed, 26 skipped, zero failures or errors**. These include real offscreen Tk fixtures, not only mocked widget calls. They are repeated checks across variants, not 1,068 unique behaviors.

| Edition | Source platform | Reported | Skipped | Failures/errors |
| --- | --- | ---: | ---: | ---: |
| Full | Windows | 197 | 1 | 0 |
| Full | Linux | 175 | 6 | 0 |
| Full | Mac | 175 | 6 | 0 |
| Academic | Windows | 197 | 1 | 0 |
| Academic | Linux | 175 | 6 | 0 |
| Academic | Mac | 175 | 6 | 0 |

All variants ran on this Windows host; this does not establish native Linux/macOS GUI or inference acceptance. Platform-specific skips are recorded in the six logs. The preceding source pass had separately passed 2,270 checks with 19 skips; those totals should not be added as unique coverage.

The installed Qwen3-4B-Q4_K_M model ran on four CPU threads with 8,192 context tokens. Its actual NativeChat streaming file-read task passed, with raw streamed content matching saved content. Actual native syntax repair also passed with a deliberately injected first failure and live repair inference. Tool effects were synthetic or withheld. The 95-token explanation sample decoded at **6.85 tokens/sec**. Both owned servers were stopped; existing application processes and model weights were left alone.

One semantic control still misread an explicit negation in original evidence despite clear checkpoint provenance. The harness cannot guarantee semantic truth from valid JSON or an authority label. No universal model-quality improvement, GPU throughput gain or full workflow acceptance is claimed.

## Delivery

Both local branches are refactor/harness-audit-20261205. Commit IDs, incremental bases and verification results are recorded in commits.json. Incremental patches build on the first source pass; combined-from-r94 patches include both passes. Source review documents are also retained under Documentation/Reviews in each repository.

The ZIP contains reports, synthetic logs/results, checksums and source patches. It contains no model weights, environments or installer payload. Existing published r94 worktrees remain untouched. Release manifests/installers must be rebuilt and verified before these source changes can be deployed or published.
