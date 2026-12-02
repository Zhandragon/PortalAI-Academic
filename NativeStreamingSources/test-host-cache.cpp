#include "portalai-host-cache.h"
#include <cassert>
#include <atomic>
#include <future>
#include <random>
int main(){
    using namespace portalai;
    auto fill=[](unsigned char * out){std::memset(out,42,16);};
    host_cache cache(32,2);
    auto a=cache.get(1,16,fill);auto b=cache.get(2,16,fill);
    assert(a && b && (*a)[0]==42 && cache.resident_bytes()==32);
    assert(!cache.get(3,16,fill)); // pinned readers cannot be evicted or exceed cap
    a.reset();auto c=cache.get(3,16,fill);assert(c && cache.resident_bytes()==32);
    assert(!cache.get(4,33,fill));
    b.reset();c.reset();
    try{cache.get(5,16,[](unsigned char *){throw std::runtime_error("read failure");});assert(false);}catch(const std::runtime_error &){}
    assert(cache.get(5,16,fill)); // failed fill must not leave a permanently pending entry
    host_cache concurrent(16,2);std::promise<void> entered,release;auto ready=release.get_future().share();
    std::atomic<int> reads{0};
    auto loader=[&](unsigned char * out){++reads;entered.set_value();ready.wait();fill(out);};
    concurrent.prefetch(9,16,loader);entered.get_future().wait();
    auto demand=std::async(std::launch::async,[&]{return concurrent.get(9,16,fill);});
    release.set_value();assert(demand.get()->at(15)==42 && reads==1);
    std::mt19937 random(92);
    for(int n=0;n<1000;++n){
        std::vector<size_t> costs={size_t(1+random()%16),size_t(1+random()%16),size_t(1+random()%16)};
        std::vector<size_t> maxima={16,32,24};size_t minimum=2,budget=minimum*(costs[0]+costs[1]+costs[2])+random()%256;
        auto slots=partition(costs,maxima,{1,9,2},minimum,budget);size_t spent=0;
        for(size_t i=0;i<3;++i){assert(slots[i]>=minimum && slots[i]<=maxima[i]);spent+=slots[i]*costs[i];}
        assert(spent<=budget);
    }
    auto weighted=partition({8,8},{32,32},{1,9},2,128);assert(weighted[1]>weighted[0]);
    try{partition({16},{32},{1},2,31);assert(false);}catch(const std::length_error &){}
    host_cache disabled(0);assert(!disabled.get(1,16,fill));
}
