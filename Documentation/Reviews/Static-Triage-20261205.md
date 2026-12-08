# Syntax and reference scan

Final scan: **5,566 Python files parsed and compiled; zero syntax errors**. Pyflakes 3.2.0 was run from an isolated audit-tools directory, not installed into any portable application environment. Runtime, vendor-named directories, site-packages and virtual environments were excluded. The tracked Windows WeightSpace grader-packages directory was included.

There were 58 undefined-name occurrences in the initial scan. Sixteen first-party occurrences were fixed: missing sys imports in three Unix science variants (two uses each), four stale Unix exit_menu references, and six legacy chat exception callbacks. The final scan reports **42 occurrences**, classified below. Counts include duplicate edition/platform copies.

| Occurrences | Location | Disposition |
| ---: | --- | --- |
| 36 | Agent/audio_inpaint_amd_entry.py and Agent/mmaudio_staged.py, six variants | net, cond and empty are initialized, captured by a lambda passed to a synchronous sampler, and deleted after the sampler returns to release memory. The static analysis warns about the later explicit deletion despite the actual call order. Source inspection found no escaping callback. These warnings were not suppressed by changing working memory-lifetime code. |
| 2 | Windows Tools/WeightSpace/grader-packages/antlr4/PredictionContext.py:532 | Undefined M in a disabled _trace_atn_sim debug print; the function returns merged. Latent third-party debug defect if tracing is enabled. Bundled dependency unchanged. |
| 2 | Windows Tools/WeightSpace/grader-packages/antlr4/tree/ParseTreePattern.py:66 | XPath is not imported by optional findAll. This is a latent third-party API defect if that API is invoked. No first-party findAll/compileParseTreePattern call was found in PortalAI's Agent or WeightSpace wrapper search. Not claimed repaired or harmless for every caller. |
| 2 | Windows Tools/WeightSpace/grader-packages/latex2sympy2_extended/latex2sympy2.py:449 | return elements is unreachable after preceding branches all return or raise. Retained with the bundled third-party dependency. |

The bundled grader library should be updated or specifically patched with dependency-integrity validation if these optional/debug APIs become needed. This pass did not silently rewrite pinned third-party packages or delete environments to remove warnings.

Other Pyflakes warning counts are retained in static-audit.json. Unused imports/assignments were not treated as automatic deletion candidates: platform/plugin import hooks and optional dependencies need caller-aware review. The scan does not detect every possible runtime defect or prove cross-platform acceptance.

Raw evidence: static-audit.json and static-findings.txt. New first-party fixes have behavioral regression coverage in test_reference_regressions.py, alongside UI/scan hook tests. All affected suites passed.
