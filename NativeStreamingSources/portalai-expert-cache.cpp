// Independently implemented PortalAI expert streaming adapter.
// Uses llama.cpp/ggml's documented graph and buffer interfaces and math kernels.
// Does not include, link, invoke or translate PolyStrata code.
// The llama_moe_cache interface below belongs to llama.cpp (MIT).
#include "llama-moe-cache.h"
#include "llama-model.h"
#include "llama-graph.h"
#include "llama-impl.h"
#include "ggml-cpu.h"
#include "portalai-slot-cache.h"
#include <cstring>
#include <stdexcept>
#include <unordered_map>

struct llama_moe_cache::impl {
    struct layer {
        int32_t index=0, experts=0, slots=0;
        ggml_backend_t backend=nullptr;
        ggml_backend_buffer_type_t buft=nullptr;
        ggml_context * context=nullptr;
        ggml_backend_buffer_t buffer=nullptr;
        ggml_tensor * map=nullptr;
        std::vector<ggml_tensor *> originals, banks;
        std::unique_ptr<portalai::slot_cache> policy;
        ~layer() { if(buffer)ggml_backend_buffer_free(buffer);if(context)ggml_free(context); }
    };
    std::vector<std::unique_ptr<layer>> layers;
    std::unordered_map<const ggml_tensor *,ggml_tensor *> bank_for;
    ggml_context * host_context=nullptr;
    ggml_backend_buffer_t host_buffer=nullptr;
    uint64_t hits=0,misses=0,uploaded=0;
    ~impl() {
        LLAMA_LOG_INFO("PortalAI streaming: hits=%llu misses=%llu uploaded=%llu bytes\n",
            (unsigned long long)hits,(unsigned long long)misses,(unsigned long long)uploaded);
        if(host_buffer)ggml_backend_buffer_free(host_buffer);
        if(host_context)ggml_free(host_context);
    }
};

llama_moe_cache::llama_moe_cache(const llama_model & model, bool no_alloc,
        const std::vector<ggml_backend_t> & backends,
        const std::vector<ggml_backend_buffer_type_t> & bufts, size_t bytes, float cpu_share)
    : pimpl(new impl) {
    if(cpu_share!=0)throw std::runtime_error("PortalAI streaming uses exact GPU expert execution; CPU-share routing is unavailable");
    if(no_alloc)throw std::runtime_error("PortalAI streaming requires explicit admitted memory; use --fit off");
    size_t one_slot_all_layers=0,alignment_reserve=0;
    for(size_t i=0;i<model.layers.size();++i) {
        const auto & source=model.layers[i];
        auto l=std::make_unique<impl::layer>();l->index=int32_t(i);
        for(auto t:{source.ffn_up_exps,source.ffn_gate_exps,source.ffn_down_exps,source.ffn_gate_up_exps})
            if(t)l->originals.push_back(t);
        if(l->originals.empty())continue;
        bool eligible=true;
        for(auto t:l->originals) {
            eligible &= t->buffer && ggml_backend_buffer_is_host(t->buffer) && ggml_is_contiguous(t)
                && t->ne[3]==1 && t->ne[2]>1 && !model.w_scales.get(t) && !model.w_scales.get_input(t);
            if(l->experts && l->experts!=t->ne[2])eligible=false;
            l->experts=int32_t(t->ne[2]);
        }
        if(!eligible)continue;
        for(size_t b=0;b<backends.size();++b) {
            if(ggml_backend_get_device(backends[b])==model.dev_layer(int(i)) &&
               ggml_backend_dev_type(ggml_backend_get_device(backends[b]))!=GGML_BACKEND_DEVICE_TYPE_CPU) {
                l->backend=backends[b];l->buft=bufts[b];break;
            }
        }
        if(!l->backend)continue;
        for(auto t:l->originals)one_slot_all_layers+=t->nb[2];
        alignment_reserve+=(l->originals.size()+1)*ggml_backend_buft_get_alignment(l->buft);
        pimpl->layers.push_back(std::move(l));
    }
    if(pimpl->layers.empty() || bytes<=alignment_reserve || !one_slot_all_layers)
        throw std::runtime_error("No compatible host expert layers for PortalAI streaming");
    size_t slots=(bytes-alignment_reserve)/one_slot_all_layers;
    if(slots<size_t(model.hparams.n_expert_used_max()))
        throw std::runtime_error("PortalAI cache cannot hold one token's complete selected expert set");
    ggml_init_params host_params={pimpl->layers.size()*ggml_tensor_overhead()+1024,nullptr,true};
    pimpl->host_context=ggml_init(host_params);
    if(!pimpl->host_context)throw std::bad_alloc();
    size_t allocated=0;
    for(auto & ptr:pimpl->layers) {
        auto & l=*ptr;l.slots=int32_t(std::min(slots,size_t(l.experts)));
        l.policy=std::make_unique<portalai::slot_cache>(l.experts,l.slots);
        ggml_init_params params={l.originals.size()*ggml_tensor_overhead()+1024,nullptr,true};
        l.context=ggml_init(params);if(!l.context)throw std::bad_alloc();
        for(auto t:l.originals) {
            auto bank=ggml_new_tensor_3d(l.context,t->type,t->ne[0],t->ne[1],l.slots);
            if(bank->nb[2]!=t->nb[2])throw std::runtime_error("Unsupported expert row layout");
            ggml_format_name(bank,"portalai.cache.%d.%s",l.index,t->name);
            l.banks.push_back(bank);pimpl->bank_for[t]=bank;
        }
        l.buffer=ggml_backend_alloc_ctx_tensors_from_buft(l.context,l.buft);
        if(!l.buffer)throw std::runtime_error("PortalAI GPU cache allocation failed");
        allocated+=ggml_backend_buffer_get_size(l.buffer);
        ggml_backend_buffer_set_usage(l.buffer,GGML_BACKEND_BUFFER_USAGE_WEIGHTS);
        l.map=ggml_new_tensor_2d(pimpl->host_context,GGML_TYPE_I32,1,l.experts);
        ggml_format_name(l.map,"portalai.lookup.%d",l.index);
    }
    if(allocated>bytes)throw std::runtime_error("Backend alignment exceeded admitted PortalAI cache size");
    pimpl->host_buffer=ggml_backend_alloc_ctx_tensors_from_buft(pimpl->host_context,ggml_backend_cpu_buffer_type());
    if(!pimpl->host_buffer)throw std::bad_alloc();
    ggml_backend_buffer_set_usage(pimpl->host_buffer,GGML_BACKEND_BUFFER_USAGE_WEIGHTS);
    for(auto & l:pimpl->layers)std::memset(l->map->data,0,ggml_nbytes(l->map));
    LLAMA_LOG_INFO("PortalAI independent expert streaming: %zu layers, %zu GPU bytes, selected experts only\n",pimpl->layers.size(),allocated);
}

llama_moe_cache::~llama_moe_cache()=default;
ggml_tensor * llama_moe_cache::get_experts(const ggml_tensor * w) const {
    auto it=pimpl->bank_for.find(w);return it==pimpl->bank_for.end()?nullptr:it->second;
}
void llama_moe_cache::place_operation(ggml_backend_sched_t scheduler,ggml_tensor * operation,const ggml_tensor * weight) const {
    // Keep large-prompt expert work on the same admitted GPU as cached decode.
    // Otherwise a backend's small-batch heuristic may use CPU arithmetic during
    // prefill, even though its expert cache is a GPU-only execution route.
    for(const auto & layer:pimpl->layers)
        if(std::find(layer->originals.begin(),layer->originals.end(),weight)!=layer->originals.end()) {
            ggml_backend_sched_set_tensor_backend(scheduler,operation,layer->backend);return;
        }
}
ggml_tensor * llama_moe_cache::get_scales(const ggml_tensor *,llama_moe_cache_scale) const {
    throw std::runtime_error("Separate expert scale tensors require a validated PortalAI adapter");
}
llama_moe_cache_lookup llama_moe_cache::build_lookup(const llm_graph_context & g,
        const llama_moe_cache_layer & info,ggml_tensor * ids) const {
    // Large prompt batches use the native selected-expert path. The bounded
    // cache applies to decode and small batches whose complete set can fit.
    for(auto & l:pimpl->layers)if(l->index==info.il) {
        if(ggml_nelements(ids)>l->slots)return {};
        auto flat=ggml_reshape_1d(g.ctx0,ggml_cont(g.ctx0,ids),ggml_nelements(ids));
        auto selected=ggml_get_rows(g.ctx0,l->map,flat);
        ggml_backend_sched_set_tensor_backend(g.sched,selected,l->backend);
        auto slots=ggml_reshape_2d(g.ctx0,selected,ids->ne[0],ids->ne[1]);
        ggml_build_forward_expand(g.gf,slots);
        return {info.il,slots,nullptr};
    }
    return {};
}
ggml_tensor * llama_moe_cache::build_experts(const llm_graph_context &,
        const llama_moe_cache_lookup & lookup,ggml_tensor * cur,ggml_tensor * ids,
        llama_moe_cache_build_experts_t build,void * data) const {
    return build(cur,ids,lookup.slots,true,data);
}
bool llama_moe_cache::copy(ggml_backend_t backend,const ggml_tensor * src,
        ggml_tensor * dst,ggml_cgraph * graph) {
    impl::layer * l=nullptr;
    for(auto & candidate:pimpl->layers)if(candidate->map==src){l=candidate.get();break;}
    if(!l)return false;
    if(backend!=l->backend)throw std::runtime_error("PortalAI lookup moved to an unadmitted device");
    const ggml_tensor * ids=nullptr;
    for(int i=0;i<ggml_graph_n_nodes(graph);++i) {
        auto node=ggml_graph_node(graph,i);
        if(node->op==GGML_OP_GET_ROWS && node->src[0]==dst){ids=node->src[1];break;}
    }
    if(!ids || ids->type!=GGML_TYPE_I32 || !ggml_is_contiguous(ids))
        throw std::runtime_error("PortalAI expert selection dependency is unavailable");
    ggml_backend_synchronize(backend);
    std::vector<int32_t> chosen(size_t(ggml_nelements(ids)));
    ggml_backend_tensor_get(ids,chosen.data(),0,ggml_nbytes(ids));
    auto writes=l->policy->admit(chosen);
    pimpl->misses+=writes.size();pimpl->hits+=chosen.size()-writes.size();
    for(const auto & w:writes)for(size_t t=0;t<l->originals.size();++t) {
        const auto original=l->originals[t];const size_t length=original->nb[2];
        ggml_backend_tensor_set(l->banks[t],static_cast<const char *>(original->data)+size_t(w.expert)*length,
            size_t(w.slot)*length,length);
        pimpl->uploaded+=length;
    }
    const auto & locations=l->policy->locations();
    ggml_backend_tensor_set(dst,locations.data(),0,locations.size()*sizeof(int32_t));
    return true;
}
int64_t llama_moe_cache::copy_experts(ggml_backend_t,const ggml_tensor *,ggml_tensor *,int64_t,int64_t) {
    return 0; // Native large-batch copying retains its exact selected-expert semantics.
}
std::map<ggml_backend_buffer_type_t,size_t> llama_moe_cache::memory_breakdown() const {
    std::map<ggml_backend_buffer_type_t,size_t> result;
    for(auto & l:pimpl->layers)result[l->buft]+=ggml_backend_buffer_get_size(l->buffer);
    result[ggml_backend_cpu_buffer_type()]+=ggml_backend_buffer_get_size(pimpl->host_buffer);
    return result;
}
