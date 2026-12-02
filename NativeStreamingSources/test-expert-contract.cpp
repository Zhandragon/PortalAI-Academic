// Check the actual backend arithmetic contract used by split expert execution.
// Slot zero must contribute exactly zero, and a real slot must match CPU math.
#include "ggml.h"
#include "ggml-backend.h"
#include "portalai-expert-view.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <stdexcept>
#include <vector>

static std::vector<float> run(ggml_backend_t backend, ggml_type type) {
    ggml_init_params params={32*ggml_tensor_overhead()+ggml_graph_overhead(),nullptr,true};
    auto ctx=ggml_init(params);
    auto weights=ggml_new_tensor_3d(ctx,type,256,32,2);
    auto staging=ggml_new_tensor_3d(ctx,type,256,32,4);
    auto input=ggml_new_tensor_3d(ctx,GGML_TYPE_F32,256,1,2);
    auto id_storage=ggml_new_tensor_2d(ctx,GGML_TYPE_I32,4,2);
    auto ids=ggml_view_2d(ctx,id_storage,2,2,id_storage->nb[1],0);
    auto result=ggml_mul_mat_id(ctx,staging,input,ids);
    if(!ggml_backend_supports_op(backend,result)){ggml_free(ctx);return {};}
    auto graph=ggml_new_graph(ctx);ggml_build_forward_expand(graph,result);
    auto buffer=ggml_backend_alloc_ctx_tensors(ctx,backend);
    if(!buffer)throw std::runtime_error("Backend allocation failed");
    ggml_backend_buffer_clear(buffer,0);
    std::vector<float> source(256*32),x(512),importance(256,1.0f);
    for(size_t i=0;i<source.size();++i)source[i]=float(int(i%19)-9)/19.0f;
    for(size_t i=0;i<x.size();++i)x[i]=float(1+i%7)/7.0f;
    std::vector<unsigned char> quantized(weights->nb[2]);
    ggml_quantize_chunk(type,source.data(),quantized.data(),0,32,256,importance.data());
    ggml_backend_tensor_set(weights,quantized.data(),weights->nb[2],quantized.size());
    ggml_backend_tensor_set(input,x.data(),0,x.size()*sizeof(float));
    int32_t selected[]={0,3,999,999,3,0,999,999};ggml_backend_tensor_set(id_storage,selected,0,sizeof(selected));
    auto from=portalai::expert_view(weights,1),to=portalai::expert_view(staging,3);
    ggml_backend_tensor_copy_async(backend,backend,&from,&to);
    std::vector<int32_t> id_span((ggml_nbytes(ids)+3)/4);
    ggml_backend_tensor_get_async(backend,ids,id_span.data(),0,ggml_nbytes(ids));ggml_backend_synchronize(backend);
    if(portalai::selected_ids(ids,id_span)!=std::vector<int32_t>({0,3,3,0}))throw std::runtime_error("Strided router ids changed");
    if(ggml_backend_graph_compute(backend,graph)!=GGML_STATUS_SUCCESS)throw std::runtime_error("Backend computation failed");
    std::vector<float> values(128);ggml_backend_tensor_get(result,values.data(),0,values.size()*sizeof(float));
    for(int i=0;i<128;++i)if((i<32||i>=96) && (!std::isfinite(values[i])||values[i]!=0.0f))throw std::runtime_error("Zero expert contributed nonzero or invalid output");
    for(float v:values)if(!std::isfinite(v))throw std::runtime_error("Nonfinite expert output");
    ggml_backend_buffer_free(buffer);ggml_free(ctx);return values;
}
int main(){
    std::setvbuf(stdout,nullptr,_IONBF,0);
    ggml_backend_load_all();
    auto cpu=ggml_backend_init_by_type(GGML_BACKEND_DEVICE_TYPE_CPU,nullptr);
    if(!cpu)throw std::runtime_error("Missing CPU backend");
    int tested=0;
    for(auto type:{GGML_TYPE_Q2_K,GGML_TYPE_Q3_K,GGML_TYPE_Q4_K,GGML_TYPE_Q5_K,GGML_TYPE_Q6_K,GGML_TYPE_Q8_0,GGML_TYPE_IQ2_XXS,GGML_TYPE_IQ2_XS,GGML_TYPE_IQ2_S,GGML_TYPE_IQ3_XXS,GGML_TYPE_IQ3_S,GGML_TYPE_IQ4_XS}){
        std::printf("CHECK CPU %s\n",ggml_type_name(type));
        auto reference=run(cpu,type);
        if(reference.empty())throw std::runtime_error("CPU reference does not support indexed experts");
        for(size_t i=0;i<ggml_backend_dev_count();++i){
            auto dev=ggml_backend_dev_get(i);
            auto kind=ggml_backend_dev_type(dev);
            if(kind!=GGML_BACKEND_DEVICE_TYPE_GPU && kind!=GGML_BACKEND_DEVICE_TYPE_IGPU)continue;
            auto backend=ggml_backend_dev_init(dev,nullptr);if(!backend)continue;
            std::printf("CHECK %s %s\n",ggml_backend_dev_name(dev),ggml_type_name(type));
            auto actual=run(backend,type);
            if(actual.empty()){
                std::printf("SKIP %s %s: device does not support indexed experts\n",ggml_backend_dev_name(dev),ggml_type_name(type));
                ggml_backend_free(backend);continue;
            }
            for(size_t j=0;j<actual.size();++j)if(std::abs(actual[j]-reference[j])>0.02f+0.02f*std::abs(reference[j]))throw std::runtime_error("GPU expert differs from CPU reference");
            std::printf("PASS %s %s zero and real expert\n",ggml_backend_dev_name(dev),ggml_type_name(type));
            ggml_backend_free(backend);++tested;
        }
    }
    ggml_backend_free(cpu);
    std::printf("CPU zero-expert contract passed; %d GPU/type comparisons passed\n",tested);
}
