// PortalAI's bounded expert-slot policy. No external implementation is embedded.
#pragma once
#include <algorithm>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <vector>

namespace portalai {
struct slot_fill { int32_t expert; int32_t slot; };
class slot_cache {
    std::vector<int32_t> locations_, occupants_;
    std::vector<uint64_t> ages_;
    uint64_t clock_ = 0;
public:
    slot_cache(int32_t experts, int32_t slots) {
        if (experts<=0 || slots<=0 || slots>experts) throw std::invalid_argument("Invalid expert cache dimensions");
        locations_.assign(experts,-1);occupants_.assign(slots,-1);ages_.assign(slots,0);
    }
    const std::vector<int32_t> & locations() const { return locations_; }
    // Reserve the complete selected set before choosing victims. An expert used
    // earlier in this same token/batch cannot be evicted by a later miss.
    std::vector<slot_fill> admit(const std::vector<int32_t> & selected) {
        std::vector<bool> needed(locations_.size(),false);
        size_t count=0;
        for (auto e:selected) {
            if (e<0 || size_t(e)>=locations_.size()) throw std::out_of_range("Invalid expert index");
            if (!needed[e]) { needed[e]=true; ++count; }
        }
        if (count>occupants_.size()) throw std::length_error("Selected experts exceed bounded cache");
        std::vector<slot_fill> writes;
        ++clock_;
        for (auto e:selected) {
            if (locations_[e]>=0) { ages_[locations_[e]]=clock_; continue; }
            int32_t victim=-1; uint64_t oldest=std::numeric_limits<uint64_t>::max();
            for (size_t s=0;s<occupants_.size();++s) {
                if (occupants_[s]<0) { victim=int32_t(s); break; }
                if (!needed[occupants_[s]] && ages_[s]<oldest) { oldest=ages_[s];victim=int32_t(s); }
            }
            if (victim<0) throw std::logic_error("No unpinned expert slot");
            if (occupants_[victim]>=0) locations_[occupants_[victim]]=-1;
            locations_[e]=victim;occupants_[victim]=e;ages_[victim]=clock_;
            writes.push_back({e,victim});
        }
        return writes;
    }
};
}
