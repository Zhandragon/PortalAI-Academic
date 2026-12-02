// Bounded descriptors for the pinned ggml backend API. No model data is owned.
#pragma once
#include "ggml.h"
#include <stdexcept>
#include <vector>
namespace portalai {
inline ggml_tensor expert_view(ggml_tensor * tensor,size_t expert) {
    if(expert>=size_t(tensor->ne[2]) || tensor->ne[3]!=1)throw std::out_of_range("Expert view outside bank");
    ggml_tensor view=*tensor;
    view.ne[2]=view.ne[3]=1;view.nb[3]=view.nb[2];
    view.data=static_cast<unsigned char *>(tensor->data)+expert*tensor->nb[2];
    view.view_src=tensor;view.view_offs=expert*tensor->nb[2];
    return view;
}
inline std::vector<int32_t> selected_ids(const ggml_tensor * ids,const std::vector<int32_t> & span) {
    std::vector<int32_t> chosen;
    for(int64_t t=0;t<ids->ne[1];++t)for(int64_t e=0;e<ids->ne[0];++e)
        chosen.push_back(span.at((size_t(t)*ids->nb[1]+size_t(e)*ids->nb[0])/sizeof(int32_t)));
    return chosen;
}
}
