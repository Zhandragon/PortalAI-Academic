#include "portalai-slot-cache.h"
#include <cassert>
#include <random>
#include <set>

int main() {
    portalai::slot_cache cache(16,4);
    assert(cache.admit({0,1,2,3}).size()==4);
    auto before=cache.locations();
    assert(cache.admit({0,4,2,5}).size()==2);
    assert(cache.locations()[0]==before[0] && cache.locations()[2]==before[2]);
    assert(cache.locations()[1]<0 && cache.locations()[3]<0);
    before=cache.locations();
    try { cache.admit({0,1,2,3,4});assert(false); } catch(const std::length_error &) {}
    assert(before==cache.locations());
    try { cache.admit({0,-1});assert(false); } catch(const std::out_of_range &) {}
    assert(before==cache.locations());
    assert(cache.admit({0,0,0}).empty());
    std::mt19937 random(20261201);
    for(int i=0;i<10000;++i) {
        std::vector<int32_t> selected;
        for(int j=0;j<4;++j)selected.push_back(int32_t(random()%16));
        before=cache.locations();auto writes=cache.admit(selected);
        std::set<int32_t> unique(selected.begin(),selected.end()), slots;
        size_t expected=0;
        for(auto e:unique) {
            assert(cache.locations()[e]>=0 && cache.locations()[e]<4);
            slots.insert(cache.locations()[e]);
            if(before[e]<0)++expected;
            else assert(cache.locations()[e]==before[e]);
        }
        assert(writes.size()==expected && slots.size()==unique.size());
        slots.clear();
        for(auto slot:cache.locations())if(slot>=0)assert(slots.insert(slot).second);
    }
}
