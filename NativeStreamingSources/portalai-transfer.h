// PortalAI bounded transfer staging. Host buffers remain alive until the
// backend event completes; unsupported asynchronous backends synchronize.
#pragma once
#include "ggml-backend.h"
#include "ggml-cpu.h"
#include <cstring>
#include <stdexcept>

namespace portalai {
class transfer_ring {
    struct lane { ggml_backend_buffer_t buffer=nullptr;ggml_backend_event_t event=nullptr;bool pending=false; } lanes_[2];
    ggml_backend_t backend_;
    size_t capacity_, current_=0;
    void wait(lane & l) {
        if(!l.pending)return;
        if(l.event)ggml_backend_event_synchronize(l.event);else ggml_backend_synchronize(backend_);
        l.pending=false;
    }
public:
    transfer_ring(ggml_backend_t backend,size_t capacity):backend_(backend),capacity_(capacity) {
        auto device=ggml_backend_get_device(backend);
        auto buft=ggml_backend_dev_host_buffer_type(device);
        if(!buft)buft=ggml_backend_cpu_buffer_type();
        for(auto & l:lanes_) {
            l.buffer=ggml_backend_buft_alloc_buffer(buft,capacity);
            if(!l.buffer) {
                for(auto & old:lanes_){if(old.event)ggml_backend_event_free(old.event);if(old.buffer)ggml_backend_buffer_free(old.buffer);}
                throw std::bad_alloc();
            }
            l.event=ggml_backend_event_new(device);
        }
    }
    ~transfer_ring(){for(auto & l:lanes_){wait(l);if(l.event)ggml_backend_event_free(l.event);if(l.buffer)ggml_backend_buffer_free(l.buffer);}}
    unsigned char * begin(){auto & l=lanes_[current_];wait(l);return static_cast<unsigned char *>(ggml_backend_buffer_get_base(l.buffer));}
    void upload(ggml_tensor * target,size_t destination,size_t source,size_t bytes) {
        if(source>capacity_||bytes>capacity_-source)throw std::out_of_range("Transfer exceeds staging reserve");
        auto data=static_cast<unsigned char *>(ggml_backend_buffer_get_base(lanes_[current_].buffer));
        ggml_backend_tensor_set_async(backend_,target,data+source,destination,bytes);
    }
    void finish(){auto & l=lanes_[current_];l.pending=true;if(l.event)ggml_backend_event_record(l.event,backend_);current_=(current_+1)%2;}
    size_t bytes() const {size_t n=0;for(const auto & l:lanes_)n+=ggml_backend_buffer_get_size(l.buffer);return n;}
};
}
