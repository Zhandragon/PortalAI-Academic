# Workflow-guidance capability review

This review compares published r94 with the local harness refactor, using source diffs, unchanged tool schemas, existing regression checks, and a small paired Qwen3-4B-Q4_K_M CPU smoke set. No additional production prompt changes were needed in this second pass. There is no observed loss in the tested workflows; this is not proof of equal capability on arbitrary tasks.

## What changed and what remains available

| Earlier guidance | Current location or replacement | Capability assessment |
| --- | --- | --- |
| Choose an output path before drafting files | Selected file workflow still names Outputs/project/file and User Folder/project/file, validates destinations and returns actual saved paths | Core tool discovery remains available; the live 4B test requests write_file before creating a file. No write schema removed. |
| Vault, sealing and account-root cautions in every prompt | Selected file workflow; account/edition restrictions also remain in core and runtime | More narrowly routed, not removed from the relevant workflow. Runtime permissions still govern effects. |
| Resource limits and no preloaded workers in every prompt | Media workflow and detailed host guidance, plus runtime admission | No model backend or memory gate removed. Placement was reviewed, not live-tested on large models. |
| Background mission arming in every prompt | Agent workflow, detailed host guidance and mission controls | No mission feature removed. No live delegation or background execution was tested. |
| Generic Autoedit/shell example in protocol correction | Correction now references the supplied schemas; media_tool includes autoedit and --help, available_tools has focused command help, and shell remains available when explicitly loaded | Avoids teaching unrelated tools the wrong route. Both old and new prompts reach actual media help in the smoke comparison. |
| Image retrieval presented as general web research | General search/read/citation first; image-specific instructions only for requests needing existing images | Both text research and existing-image selection retain the appropriate web actions in the live comparison. |
| Named Wikipedia exception | General observed-source research; no provider removed | Wording removed, not a source filter. Provider coverage was inspected, not exhaustively tested online. |
| Success ends execution | Success ends that operation; inspect remaining requirements | Fixes premature completion of multi-step work. Both prompts continued to file b after a confirmed receipt for file a in this smoke test. |
| One assumed Python script path | Bundled interpreter with the actual script path | More general routing, preserving the launch environment. |

The core, file, web, media, agents and science snapshot menus have identical tool definitions between the two revisions. This statement applies to those six captured menus; the earlier refactor intentionally corrected observation-dependent desktop schemas separately.

Progressive guidance character counts (component only, not the entire request): core 1,658 -> 1,147; file 3,165 -> 2,880; web 2,835 -> 2,313; media 3,494 -> 3,108; agents 1,978 -> 1,575; science 2,095 -> 1,584. Smaller text is not by itself a quality or speed measurement.

## Live 4B observations

Installed model: Qwen3-4B-Q4_K_M.gguf. Four CPU threads, 8,192-token context, temperature 0, seed 42, output cap 160. This is the installed 4B Qwen model, not a benchmark of the larger Qwen4 family. Runtime files and model checksum were verified; no new weights downloaded. All tool effects were synthetic or withheld.

| Check | r94 guidance | Revised guidance | Interpretation |
| --- | --- | --- | --- |
| Discover a file-writing tool | Pass | Pass | Valid tool_help call for write_file; tests discovery, not a completed artifact. |
| Continue after one completed file write | Pass | Pass | Requests file b without replaying file a. |
| Text research with no images requested | Pass | Pass | Structured web search. |
| Retrieve an existing image | Pass | Pass | Structured web image_search. |
| File-format repair using actual host history shape | Pass | Pass | Fresh structured write_file, valid arguments. No actual write executed. |
| Dedicated media help | Valid extra discovery, then pass | Valid extra discovery, then pass | Both reload media_tool/available_tools, then issue media_tool autoedit --help. Extra discovery is inefficient but is not a loss of capability. |
| 17 x 23, integer only | Incorrect: 491 | Correct: 391 | A single model reasoning observation, not proof that the refactor improves arithmetic. |

The first synthetic format-repair fixture wrongly inserted the rejected printed command as a final assistant message. After the host merged system contexts, the runtime treated that assistant text as a continuation prefix and emitted one token while echoing it. The production repair path deliberately does not insert rejected text. Those two original failures are retained in qwen4b-guidance-comparison.json for transparency, but are not scored as production failures. Corrected requests and results are in qwen4b-followup.json. An additional check injected a printed-command failure into the actual NativeChat repair method and used real streaming inference for the repair; it returned a schema-valid write_file call without dispatching any tool.

The actual NativeChat streaming worker also completed a synthetic read_file task. Its raw server content matched the saved assistant text exactly. No private chat or real user document was used.

A conflicting-summary control failed: the original user explicitly said no experiment was performed, but the model returned experiment_performed=true despite the source being present verbatim and the assistant checkpoint labeled fallible. It correctly rejected the causation claim. This is an observed model evidence-weighting error, not missing original text or a syntactic dispatch failure. Provenance labels help establish authority; they cannot force semantic correctness. No benchmark-specific exception was added to production guidance.

The 95-token explanation sample decoded at 6.846 tokens/sec. This is CPU-only, warm/cache-influenced and not a flash-drive load or GPU throughput benchmark. The paired order was fixed (r94 before revised), and prompt-cache effects were not controlled. No aggregate accuracy percentage or speedup is claimed.

## Limits

The tests establish preserved schema availability and a few representative next actions, not end-to-end acceptance of arbitrary coding, media, science, browser or mission workflows. Large MoE/GLM, GPU offload, native macOS/Linux UI execution and store installers were not exercised. Actual native repair and file-read paths were checked separately from direct-server prompt comparisons. Both owned test servers were stopped afterward.
