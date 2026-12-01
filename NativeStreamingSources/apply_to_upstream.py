"""Apply PortalAI's implementation to the exact pinned llama.cpp interface."""
import argparse,json,pathlib,shutil,subprocess
HERE=pathlib.Path(__file__).resolve().parent
def main():
    parser=argparse.ArgumentParser();parser.add_argument('source',type=pathlib.Path);args=parser.parse_args()
    source=args.source.resolve()
    expected=json.loads((HERE/'upstream.json').read_text())['commit']
    actual=subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip()
    if actual!=expected:raise RuntimeError('Unexpected upstream revision; revalidate interfaces before updating')
    changes={
      'src/CMakeLists.txt':('    llama-moe-cache.cpp','    portalai-expert-cache.cpp'),
      'src/llama-model.cpp':('    ml.init_mappings(true, use_mlock ? &pimpl->mlock_mmaps : nullptr);',
          '    // Expert models may exceed physical RAM. Demand-page host experts;\n    // resident device weights are still uploaded by the normal loader.\n    ml.init_mappings(hparams.n_expert == 0, use_mlock ? &pimpl->mlock_mmaps : nullptr);'),
      'src/llama-moe-cache.h':('    ggml_tensor * get_experts(const ggml_tensor * w) const;',
          '    ggml_tensor * get_experts(const ggml_tensor * w) const;\n    void place_operation(ggml_backend_sched_t scheduler, ggml_tensor * operation, const ggml_tensor * weight) const;'),
      'src/llama-graph.cpp':('    if (w->type == GGML_TYPE_NVFP4) {\n        ggml_prec_set_acc(res, GGML_PREC_BF16);\n    }\n\n    // after the NVFP4 default, so that the policy can request a higher precision',
          '    if (moe_cache) moe_cache->place_operation(sched, res, w);\n\n    if (w->type == GGML_TYPE_NVFP4) {\n        ggml_prec_set_acc(res, GGML_PREC_BF16);\n    }\n\n    // after the NVFP4 default, so that the policy can request a higher precision')}
    for name,(before,after) in changes.items():
        path=source/name;text=path.read_text()
        if after in text:continue
        # The precision block occurs in regular and expert matrix operations;
        # only the expert operation has the cache and slot-map contract.
        if name.endswith('llama-graph.cpp'):
            pos=text.index('ggml_tensor * llm_graph_context::build_lora_mm_id(')
            head,text=text[:pos],text[pos:]
        else:head=''
        if text.count(before)!=1:raise RuntimeError('Upstream interface changed: '+name)
        path.write_text(head+text.replace(before,after),newline='\n')
    for name in ('portalai-expert-cache.cpp','portalai-slot-cache.h'):
        shutil.copyfile(HERE/name,source/'src'/name)
    print('Applied independent PortalAI cache; upstream cache implementation excluded from build')
if __name__=='__main__':main()
