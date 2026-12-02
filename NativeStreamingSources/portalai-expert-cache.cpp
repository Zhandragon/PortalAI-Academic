// Independently written PortalAI expert streaming, generation 2.
// llama.cpp/ggml supply graphs, scheduling and math. No Maya/PolyStrata code.
#include "llama-moe-cache.h"
#include "llama-model.h"
#include "llama-graph.h"
#include "llama-impl.h"
#include "ggml-cpu.h"
#include "portalai-slot-cache.h"
#include "portalai-host-cache.h"
#include "portalai-transfer.h"
#include "portalai-expert-view.h"
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <set>
#include <unordered_map>

namespace {
size_t option(const char * name,size_t fallback,size_t maximum) {
    const char * raw=std::getenv(name);if(!raw||!*raw)return fallback;
    char * end=nullptr;auto n=std::strtoull(raw,&end,10);
    if(*raw=='-'||!end||*end||n>maximum)throw std::runtime_error(std::string("Invalid ")+name);
    return size_t(n);
}
size_t align_up(size_t n,size_t a){return (n+a-1)/a*a;}
}
struct llama_moe_cache::impl {
    struct layer {
        int32_t index=0,experts=0,slots=0,cpu_slots=0;
        size_t expert_bytes=0;
        uint64_t requests=0,misses=0;
        ggml_backend_t backend=nullptr;
        ggml_backend_buffer_type_t buft=nullptr;
        ggml_context * context=nullptr;
        ggml_backend_buffer_t buffer=nullptr;
        ggml_tensor * map=nullptr,* cpu_map=nullptr;
        std::vector<ggml_tensor *> originals,banks,cpu_banks;
        std::vector<int32_t> gpu_locations;
        std::vector<uint64_t> frequency;
        std::unique_ptr<portalai::slot_cache> policy;
        ~layer(){if(buffer)ggml_backend_buffer_free(buffer);if(context)ggml_free(context);}
    };
    std::vector<std::unique_ptr<layer>> layers;
    std::unordered_map<const ggml_tensor *,ggml_tensor *> bank_for,cpu_bank_for;
    std::unordered_map<ggml_backend_t,std::unique_ptr<portalai::transfer_ring>> transfers;
    std::unique_ptr<portalai::host_cache> host;
    ggml_backend_t cpu=nullptr;
    ggml_context * host_context=nullptr,* cpu_context=nullptr;
    ggml_backend_buffer_t host_buffer=nullptr,cpu_buffer=nullptr;
    bool building_cpu=false,async=true;
    float cpu_share=0;
    size_t prefetch=0;
    std::string profile;
    uint64_t hits=0,misses=0,uploaded=0,cpu_experts=0,steps=0,staged_hits=0,staged_misses=0;
    void save_profile() const {
        if(profile.empty())return;
        std::ofstream out(profile,std::ios::trunc);
        for(const auto & l:layers)out<<l->index<<' '<<l->requests<<' '<<l->misses<<'\n';
        // The numeric layer records remain readable by earlier versions. The
        // footer proves which execution branches a live validation exercised.
        out<<"# cpu_experts="<<cpu_experts<<" gpu_cache_hits="<<hits<<" gpu_cache_fills="<<misses<<" uploaded_bytes="<<uploaded
           <<" staged_device_copies="<<staged_hits<<" staged_host_copies="<<staged_misses<<'\n';
    }
    static uint64_t key(const layer & l,int32_t e){return (uint64_t(uint32_t(l.index))<<32)|uint32_t(e);}
    static portalai::host_cache::loader reader(const layer & l,int32_t expert) {
        auto tensors=l.originals; // immutable mmap spans, worker joined before release
        return [tensors,expert](unsigned char * output) {
            for(auto t:tensors){std::memcpy(output,static_cast<const char *>(t->data)+size_t(expert)*t->nb[2],t->nb[2]);output+=t->nb[2];}
        };
    }
    portalai::host_cache::handle read(const layer & l,int32_t e){return host->get(key(l,e),l.expert_bytes,reader(l,e));}
    void read_ahead(const layer & current) {
        if(!prefetch)return;
        auto it=std::find_if(layers.begin(),layers.end(),[&](const std::unique_ptr<layer> & l){return l.get()==&current;});
        if(it==layers.end()||++it==layers.end())return;
        auto & next=**it;std::vector<int32_t> candidates;
        for(int32_t e=0;e<next.experts;++e)if(next.frequency[e] && next.policy->locations()[e]<0)candidates.push_back(e);
        std::sort(candidates.begin(),candidates.end(),[&](int32_t a,int32_t b){return next.frequency[a]>next.frequency[b];});
        for(size_t i=0;i<std::min(prefetch,candidates.size());++i){auto e=candidates[i];host->prefetch(key(next,e),next.expert_bytes,reader(next,e));}
    }
    void fill(layer & l,const portalai::slot_fill & w) {
        auto bytes=read(l,w.expert);size_t offset=0;
        auto ring=async?transfers.at(l.backend).get():nullptr;
        unsigned char * stage=ring?ring->begin():nullptr;
        for(size_t t=0;t<l.originals.size();++t){
            auto original=l.originals[t];auto n=original->nb[2];
            const void * input=bytes?bytes->data()+offset:static_cast<const unsigned char *>(original->data)+size_t(w.expert)*n;
            if(ring){std::memcpy(stage+offset,input,n);ring->upload(l.banks[t],size_t(w.slot+1)*n,offset,n);}
            else ggml_backend_tensor_set(l.banks[t],input,size_t(w.slot+1)*n,n);
            offset+=n;uploaded+=n;
        }
        if(ring)ring->finish();
    }
    bool copy_staged(ggml_backend_t backend,const ggml_tensor * src,ggml_tensor * dst,ggml_cgraph * graph) {
        layer * l=nullptr;size_t tensor_index=0,host_offset=0;
        for(auto & candidate:layers){
            auto it=std::find(candidate->originals.begin(),candidate->originals.end(),src);
            if(it!=candidate->originals.end()){l=candidate.get();tensor_index=size_t(it-candidate->originals.begin());break;}
        }
        if(!l || !ggml_graph_n_nodes(graph))return false;
        auto node=ggml_graph_node(graph,0);
        if(node->op!=GGML_OP_MUL_MAT_ID || node->src[0]!=dst)return false;
        if(backend!=l->backend)throw std::runtime_error("Staged experts moved to an unadmitted device");
        auto ids=node->src[2];
        if(ids->type!=GGML_TYPE_I32 || ids->ne[2]!=1 || ids->ne[3]!=1 || ids->nb[0]%4 || ids->nb[1]%4)return false;
        // Router top-k ids are often a strided view of a full argsort. Read
        // their complete byte span, then gather only the selected coordinates.
        std::vector<int32_t> span((ggml_nbytes(ids)+3)/4);
        ggml_backend_tensor_get_async(backend,ids,span.data(),0,ggml_nbytes(ids));ggml_backend_synchronize(backend);
        auto chosen=portalai::selected_ids(ids,span);
        std::set<int32_t> unique(chosen.begin(),chosen.end());
        for(auto e:unique){
            if(e<0 || e>=l->experts)throw std::runtime_error("Invalid staged expert index");
            ++l->requests;++l->frequency[e];if(l->policy->locations()[e]<0)++l->misses;else ++hits;
        }
        // A large batch can exceed the persistent bank. Retain its hottest
        // subset, then materialize every selected expert in the scheduler's
        // already-budgeted staging tensor. Never drop an overflow expert.
        std::vector<int32_t> retain(unique.begin(),unique.end());
        std::stable_sort(retain.begin(),retain.end(),[&](int32_t a,int32_t b){
            bool ah=l->policy->locations()[a]>=0,bh=l->policy->locations()[b]>=0;
            if(ah!=bh)return ah;
            return l->frequency[a]>l->frequency[b];
        });
        if(retain.size()>size_t(l->slots))retain.resize(size_t(l->slots));
        auto writes=l->policy->admit(retain);misses+=writes.size();
        for(const auto & w:writes)fill(*l,w);
        for(size_t t=0;t<tensor_index;++t)host_offset+=l->originals[t]->nb[2];
        auto n=src->nb[2];
        for(auto e:unique){
            auto slot=l->policy->locations()[e];
            if(slot>=0){
                auto from=portalai::expert_view(l->banks[tensor_index],size_t(slot+1));
                auto to=portalai::expert_view(dst,size_t(e));
                // Backend copy consumes these descriptors synchronously; its
                // queued transfer refers to the persistent bank/staging data.
                ggml_backend_tensor_copy_async(backend,backend,&from,&to);
                ++staged_hits;
            }else{
                auto bytes=read(*l,e);
                const void * input=bytes?bytes->data()+host_offset:static_cast<const unsigned char *>(src->data)+size_t(e)*n;
                auto ring=async?transfers.at(backend).get():nullptr;
                if(ring){auto stage=ring->begin();std::memcpy(stage,input,n);ring->upload(dst,size_t(e)*n,0,n);ring->finish();}
                else ggml_backend_tensor_set(dst,input,size_t(e)*n,n);
                uploaded+=n;++staged_misses;
            }
            // CUDA's quantized matmul may read padding after a selected run.
            // Read only this immutable source tail, not an entire cold expert.
            if(e+1<l->experts && !unique.count(e+1)){
                auto offset=size_t(e+1)*n;auto padding=std::min<size_t>(n,512);
                ggml_backend_tensor_set_async(backend,dst,static_cast<const unsigned char *>(src->data)+offset,offset,padding);
            }
        }
        read_ahead(*l);if(++steps%512==0)save_profile();return true;
    }
    ~impl() {
        host.reset();transfers.clear(); // finish workers/uploads before freeing banks
        LLAMA_LOG_INFO("PortalAI streaming v2: hits=%llu misses=%llu uploaded=%llu bytes cpu_experts=%llu\n",
            (unsigned long long)hits,(unsigned long long)misses,(unsigned long long)uploaded,(unsigned long long)cpu_experts);
        save_profile();
        if(cpu_buffer)ggml_backend_buffer_free(cpu_buffer);
        if(cpu_context)ggml_free(cpu_context);
        if(host_buffer)ggml_backend_buffer_free(host_buffer);
        if(host_context)ggml_free(host_context);
    }
};
llama_moe_cache::llama_moe_cache(const llama_model & model,bool no_alloc,
        const std::vector<ggml_backend_t> & backends,
        const std::vector<ggml_backend_buffer_type_t> & bufts,size_t bytes,float cpu_share):pimpl(new impl) {
    if(no_alloc)throw std::runtime_error("PortalAI streaming requires an admitted budget; use --fit off");
    if(!std::isfinite(cpu_share)||cpu_share<0||cpu_share>1)throw std::runtime_error("Invalid CPU expert share");
    pimpl->cpu_share=cpu_share;
    pimpl->async=option("PORTALAI_STREAM_ASYNC",1,1)!=0;
    pimpl->prefetch=option("PORTALAI_STREAM_PREFETCH",2,8);
    size_t host_bytes=option("PORTALAI_STREAM_RAM_MIB",0,1048576)*size_t(1024*1024);
    if(const char * path=std::getenv("PORTALAI_STREAM_PROFILE"))pimpl->profile=path;
    for(auto b:backends)if(ggml_backend_dev_type(ggml_backend_get_device(b))==GGML_BACKEND_DEVICE_TYPE_CPU)pimpl->cpu=b;
    if(cpu_share && !pimpl->cpu)throw std::runtime_error("CPU expert execution needs a CPU backend");
    size_t reserve=0,largest=0,cpu_bytes=0;
    std::vector<size_t> costs,maximum;std::vector<double> demand;
    std::unordered_map<int,double> history;
    if(!pimpl->profile.empty()){
        std::ifstream in(pimpl->profile);int index;uint64_t calls,misses;
        for(size_t n=0;n<1024 && in>>index>>calls>>misses;++n)
            if(index>=0 && index<1024 && calls && misses<=calls)history[index]=1.0+8.0*double(misses)/double(calls);
    }
    for(size_t i=0;i<model.layers.size();++i) {
        // The target graph never runs the MTP block; its separate draft context owns that work.
        if(i>=model.hparams.n_layer())continue;
        const auto & source=model.layers[i];auto l=std::make_unique<impl::layer>();l->index=int32_t(i);
        for(auto t:{source.ffn_up_exps,source.ffn_gate_exps,source.ffn_down_exps,source.ffn_gate_up_exps})if(t)l->originals.push_back(t);
        if(l->originals.empty())continue;
        bool eligible=true;
        for(auto t:l->originals) {
            eligible &= t->buffer && ggml_backend_buffer_is_host(t->buffer) && ggml_is_contiguous(t)
                && t->ne[3]==1 && t->ne[2]>1 && !model.w_scales.get(t) && !model.w_scales.get_input(t);
            if(l->experts && l->experts!=t->ne[2])eligible=false;
            l->experts=int32_t(t->ne[2]);l->expert_bytes+=t->nb[2];
        }
        if(!eligible)continue;
        for(size_t b=0;b<backends.size();++b)if(ggml_backend_get_device(backends[b])==model.dev_layer(int(i)) &&
            ggml_backend_dev_type(ggml_backend_get_device(backends[b]))!=GGML_BACKEND_DEVICE_TYPE_CPU){
            l->backend=backends[b];l->buft=bufts[b];break;
        }
        if(!l->backend)continue;
        // GPU kernels do not share the CPU kernel's negative-ID skip contract.
        // Slot zero is an immutable, all-zero expert; real experts start at one.
        // Reserve its quantized bytes in the same admitted GPU budget.
        reserve+=l->expert_bytes+(l->originals.size()+1)*ggml_backend_buft_get_alignment(l->buft);
        costs.push_back(l->expert_bytes);maximum.push_back(size_t(l->experts));
        demand.push_back(history.count(int(i))?history[int(i)]:1.0);
        largest=std::max(largest,l->expert_bytes);
        l->cpu_slots=cpu_share?int32_t(model.hparams.n_expert_used_max()):0;
        size_t needed=0,a=ggml_backend_buft_get_alignment(ggml_backend_cpu_buffer_type());
        for(auto t:l->originals)needed=align_up(needed,a)+size_t(l->cpu_slots)*t->nb[2];
        cpu_bytes=std::max(cpu_bytes,needed);
        pimpl->layers.push_back(std::move(l));
    }
    if(pimpl->layers.empty()||bytes<=reserve)throw std::runtime_error("No compatible host expert layers for PortalAI streaming");
    auto allocation=portalai::partition(costs,maximum,demand,size_t(model.hparams.n_expert_used_max()),bytes-reserve);
    pimpl->host=std::make_unique<portalai::host_cache>(host_bytes,pimpl->prefetch);
    ggml_init_params hp={pimpl->layers.size()*2*ggml_tensor_overhead()+1024,nullptr,true};
    pimpl->host_context=ggml_init(hp);if(!pimpl->host_context)throw std::bad_alloc();
    if(cpu_bytes){
        ggml_init_params cp={pimpl->layers.size()*4*ggml_tensor_overhead()+1024,nullptr,true};
        pimpl->cpu_context=ggml_init(cp);if(!pimpl->cpu_context)throw std::bad_alloc();
        pimpl->cpu_buffer=ggml_backend_buft_alloc_buffer(ggml_backend_cpu_buffer_type(),cpu_bytes);
        if(!pimpl->cpu_buffer)throw std::bad_alloc();
        ggml_backend_buffer_set_usage(pimpl->cpu_buffer,GGML_BACKEND_BUFFER_USAGE_WEIGHTS);
    }
    size_t allocated=0;
    for(size_t i=0;i<pimpl->layers.size();++i){
        auto & l=*pimpl->layers[i];l.slots=int32_t(allocation[i]);
        l.policy=std::make_unique<portalai::slot_cache>(l.experts,l.slots);
        l.frequency.assign(l.experts,0);l.gpu_locations.assign(l.experts,0);
        ggml_init_params params={l.originals.size()*ggml_tensor_overhead()+1024,nullptr,true};
        l.context=ggml_init(params);if(!l.context)throw std::bad_alloc();
        size_t cpu_offset=0;
        for(auto t:l.originals){
            auto bank=ggml_new_tensor_3d(l.context,t->type,t->ne[0],t->ne[1],l.slots+1);
            if(bank->nb[2]!=t->nb[2])throw std::runtime_error("Unsupported expert row layout");
            ggml_format_name(bank,"portalai.cache.%d.%s",l.index,t->name);
            l.banks.push_back(bank);pimpl->bank_for[t]=bank;
            if(l.cpu_slots){
                auto host_bank=ggml_new_tensor_3d(pimpl->cpu_context,t->type,t->ne[0],t->ne[1],l.cpu_slots);
                cpu_offset=align_up(cpu_offset,ggml_backend_buft_get_alignment(ggml_backend_cpu_buffer_type()));
                auto base=static_cast<unsigned char *>(ggml_backend_buffer_get_base(pimpl->cpu_buffer));
                ggml_backend_tensor_alloc(pimpl->cpu_buffer,host_bank,base+cpu_offset);cpu_offset+=ggml_nbytes(host_bank);
                ggml_format_name(host_bank,"portalai.cpu.%d.%s",l.index,t->name);
                l.cpu_banks.push_back(host_bank);pimpl->cpu_bank_for[t]=host_bank;
            }
        }
        l.buffer=ggml_backend_alloc_ctx_tensors_from_buft(l.context,l.buft);
        if(!l.buffer)throw std::runtime_error("PortalAI GPU cache allocation failed");
        ggml_backend_buffer_clear(l.buffer,0);
        allocated+=ggml_backend_buffer_get_size(l.buffer);
        ggml_backend_buffer_set_usage(l.buffer,GGML_BACKEND_BUFFER_USAGE_WEIGHTS);
        l.map=ggml_new_tensor_2d(pimpl->host_context,GGML_TYPE_I32,1,l.experts);
        ggml_format_name(l.map,"portalai.lookup.%d",l.index);
        if(l.cpu_slots){l.cpu_map=ggml_new_tensor_2d(pimpl->host_context,GGML_TYPE_I32,1,l.experts);ggml_format_name(l.cpu_map,"portalai.cpu_lookup.%d",l.index);}
        if(pimpl->async && !pimpl->transfers.count(l.backend))pimpl->transfers[l.backend]=std::make_unique<portalai::transfer_ring>(l.backend,largest);
    }
    if(allocated>bytes)throw std::runtime_error("Backend alignment exceeded admitted PortalAI GPU cache size");
    pimpl->host_buffer=ggml_backend_alloc_ctx_tensors_from_buft(pimpl->host_context,ggml_backend_cpu_buffer_type());
    if(!pimpl->host_buffer)throw std::bad_alloc();
    ggml_backend_buffer_set_usage(pimpl->host_buffer,GGML_BACKEND_BUFFER_USAGE_WEIGHTS);
    for(auto & l:pimpl->layers){std::memset(l->map->data,0xff,ggml_nbytes(l->map));if(l->cpu_map)std::memset(l->cpu_map->data,0xff,ggml_nbytes(l->cpu_map));}
    LLAMA_LOG_INFO("PortalAI independent streaming v2: %zu layers GPU=%zu RAM-cache=%zu CPU-staging=%zu async=%d prefetch=%zu cpu-share=%.2f; experimental/unvalidated on this host\n",
        pimpl->layers.size(),allocated,host_bytes,cpu_bytes,int(pimpl->async),pimpl->prefetch,double(cpu_share));
}
llama_moe_cache::~llama_moe_cache()=default;
ggml_tensor * llama_moe_cache::get_experts(const ggml_tensor * w) const {
    const auto & banks=pimpl->building_cpu?pimpl->cpu_bank_for:pimpl->bank_for;
    auto it=banks.find(w);return it==banks.end()?nullptr:it->second;
}
void llama_moe_cache::place_operation(ggml_backend_sched_t scheduler,ggml_tensor * operation,const ggml_tensor * weight) const {
    for(const auto & l:pimpl->layers)if(std::find(l->originals.begin(),l->originals.end(),weight)!=l->originals.end()){
        ggml_backend_sched_set_tensor_backend(scheduler,operation,pimpl->building_cpu?pimpl->cpu:l->backend);return;
    }
}
ggml_tensor * llama_moe_cache::get_scales(const ggml_tensor *,llama_moe_cache_scale) const {
    throw std::runtime_error("Separate expert scale tensors need an admitted PortalAI adapter");
}
llama_moe_cache_lookup llama_moe_cache::build_lookup(const llm_graph_context & g,
        const llama_moe_cache_layer & info,ggml_tensor * ids) const {
    for(auto & l:pimpl->layers)if(l->index==info.il){
        if(ggml_nelements(ids)>l->slots)return {}; // prompt batches use native expert staging
        bool hybrid=l->cpu_map && ids->ne[1]==1 && !info.weight_before_ffn;
        auto flat=ggml_reshape_1d(g.ctx0,ggml_cont(g.ctx0,ids),ggml_nelements(ids));
        auto selected=ggml_get_rows(g.ctx0,l->map,flat);
        ggml_set_name(selected,hybrid?"portalai.hybrid.lookup":"portalai.gpu.lookup");
        ggml_backend_sched_set_tensor_backend(g.sched,selected,l->backend);
        auto slots=ggml_reshape_2d(g.ctx0,selected,ids->ne[0],ids->ne[1]);ggml_build_forward_expand(g.gf,slots);
        ggml_tensor * cpu_ids=nullptr;
        if(hybrid){
            auto cpu_selected=ggml_get_rows(g.ctx0,l->cpu_map,flat);
            ggml_backend_sched_set_tensor_backend(g.sched,cpu_selected,pimpl->cpu);
            cpu_ids=ggml_reshape_2d(g.ctx0,cpu_selected,ids->ne[0],ids->ne[1]);
        }
        return {info.il,slots,cpu_ids};
    }
    return {};
}
ggml_tensor * llama_moe_cache::build_experts(const llm_graph_context & g,
        const llama_moe_cache_lookup & lookup,ggml_tensor * cur,ggml_tensor * ids,
        llama_moe_cache_build_experts_t build,void * data) const {
    auto gpu_result=build(cur,ids,lookup.slots,true,data);
    if(!lookup.cpu_ids)return gpu_result;
    // GPU first; ggml prefetches CPU inputs from the earlier router split, then
    // dispatches GPU asynchronously before CPU. Join only at the sum.
    ggml_build_forward_expand(g.gf,gpu_result);pimpl->building_cpu=true;
    ggml_tensor * cpu_result;
    try{cpu_result=build(cur,ids,lookup.cpu_ids,true,data);}catch(...){pimpl->building_cpu=false;throw;}
    pimpl->building_cpu=false;
    std::set<ggml_tensor *> visited;
    std::function<void(ggml_tensor *)> place=[&](ggml_tensor * t){
        if(!t||t==cur||t==ids||t==lookup.cpu_ids||t->buffer||!visited.insert(t).second)return;
        for(auto source:t->src)place(source);ggml_backend_sched_set_tensor_backend(g.sched,t,pimpl->cpu);
    };
    place(cpu_result);ggml_build_forward_expand(g.gf,cpu_result);
    auto sum=ggml_add(g.ctx0,gpu_result,cpu_result);
    for(auto & l:pimpl->layers)if(l->index==lookup.il)ggml_backend_sched_set_tensor_backend(g.sched,sum,l->backend);
    return sum;
}
bool llama_moe_cache::copy(ggml_backend_t backend,const ggml_tensor * src,ggml_tensor * dst,ggml_cgraph * graph) {
    impl::layer * l=nullptr;
    for(auto & candidate:pimpl->layers)if(candidate->map==src){l=candidate.get();break;}
    if(!l)return pimpl->copy_staged(backend,src,dst,graph);
    if(backend!=l->backend)throw std::runtime_error("PortalAI lookup moved to an unadmitted device");
    const ggml_tensor * ids=nullptr;bool hybrid=false;
    for(int i=0;i<ggml_graph_n_nodes(graph);++i){
        auto node=ggml_graph_node(graph,i);
        if(node->op==GGML_OP_GET_ROWS && node->src[0]==dst){ids=node->src[1];hybrid=std::string(node->name)=="portalai.hybrid.lookup";break;}
    }
    if(!ids||ids->type!=GGML_TYPE_I32||!ggml_is_contiguous(ids))throw std::runtime_error("Expert selection dependency unavailable");
    std::vector<int32_t> chosen(size_t(ggml_nelements(ids)));
    ggml_backend_tensor_get_async(backend,ids,chosen.data(),0,ggml_nbytes(ids));ggml_backend_synchronize(backend);
    std::vector<int32_t> gpu_selected,cpu_selected;std::set<int32_t> seen;
    size_t cold=0;std::set<int32_t> unique(chosen.begin(),chosen.end());
    for(auto e:unique){if(e<0||e>=l->experts)throw std::runtime_error("Invalid selected expert index");if(l->policy->locations()[e]<0)++cold;}
    size_t cpu_limit=(hybrid && chosen.size()<=size_t(l->cpu_slots))?size_t(std::floor(cold*pimpl->cpu_share)):0;
    if(l->requests && l->requests%1024==0)for(auto & frequency:l->frequency)frequency/=2;
    for(auto e:chosen){
        if(e<0||e>=l->experts)throw std::runtime_error("Invalid selected expert index");
        if(!seen.insert(e).second)continue;
        ++l->frequency[e];++l->requests;bool miss=l->policy->locations()[e]<0;if(miss)++l->misses;
        if(miss && cpu_selected.size()<cpu_limit)cpu_selected.push_back(e);else gpu_selected.push_back(e);
    }
    if(l->cpu_map)std::memset(l->cpu_map->data,0xff,ggml_nbytes(l->cpu_map));
    for(size_t s=0;s<cpu_selected.size();++s){
        auto e=cpu_selected[s];auto bytes=pimpl->read(*l,e);size_t offset=0;
        for(size_t t=0;t<l->originals.size();++t){
            auto original=l->originals[t];auto n=original->nb[2];
            const void * input=bytes?bytes->data()+offset:static_cast<const unsigned char *>(original->data)+size_t(e)*n;
            std::memcpy(static_cast<char *>(l->cpu_banks[t]->data)+s*n,input,n);offset+=n;
        }
        static_cast<int32_t *>(l->cpu_map->data)[e]=int32_t(s);++pimpl->cpu_experts;
    }
    auto writes=l->policy->admit(gpu_selected);
    pimpl->misses+=writes.size();pimpl->hits+=gpu_selected.size()-writes.size();
    for(const auto & w:writes)pimpl->fill(*l,w);
    std::fill(l->gpu_locations.begin(),l->gpu_locations.end(),0);
    for(auto e:gpu_selected)l->gpu_locations[e]=l->policy->locations()[e]+1;
    // Stable layer-owned storage survives until the next router synchronization.
    ggml_backend_tensor_set_async(backend,dst,l->gpu_locations.data(),0,l->gpu_locations.size()*sizeof(int32_t));
    pimpl->read_ahead(*l);if(++pimpl->steps%512==0)pimpl->save_profile();return true;
}
int64_t llama_moe_cache::copy_experts(ggml_backend_t,const ggml_tensor *,ggml_tensor *,int64_t,int64_t){return 0;}
std::map<ggml_backend_buffer_type_t,size_t> llama_moe_cache::memory_breakdown() const {
    std::map<ggml_backend_buffer_type_t,size_t> result;
    for(auto & l:pimpl->layers)result[l->buft]+=ggml_backend_buffer_get_size(l->buffer);
    auto cpu=ggml_backend_cpu_buffer_type();result[cpu]+=ggml_backend_buffer_get_size(pimpl->host_buffer);
    if(pimpl->cpu_buffer)result[cpu]+=ggml_backend_buffer_get_size(pimpl->cpu_buffer);
    if(pimpl->host)result[cpu]+=pimpl->host->resident_bytes();
    for(auto & entry:pimpl->transfers)result[cpu]+=entry.second->bytes();
    return result;
}
