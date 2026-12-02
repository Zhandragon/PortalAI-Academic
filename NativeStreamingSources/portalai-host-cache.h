// PortalAI-owned bounded, immutable host expert cache and read-ahead worker.
// No Maya or PolyStrata implementation is used.
#pragma once
#include <algorithm>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <unordered_map>
#include <vector>

namespace portalai {
class host_cache {
public:
    using block = std::vector<unsigned char>;
    using handle = std::shared_ptr<const block>;
    using loader = std::function<void(unsigned char *)>;
private:
    struct entry { std::shared_ptr<block> data; uint64_t age=0, uses=0; bool ready=false; };
    struct job { uint64_t key; size_t size; loader read; };
    size_t limit_, bytes_=0, pending_limit_;
    uint64_t clock_=0;
    bool stopping_=false;
    std::unordered_map<uint64_t,entry> entries_;
    std::deque<job> jobs_;
    std::mutex mutex_;
    std::condition_variable changed_;
    std::thread worker_;
    // Outstanding readers pin immutable entries. An allocation is refused if
    // pinned data would exceed the limit; callers may read the original mmap.
    bool room(size_t size) {
        if(size>limit_)return false;
        while(bytes_>limit_-size) {
            auto victim=entries_.end();
            for(auto it=entries_.begin();it!=entries_.end();++it) {
                if(!it->second.ready || it->second.data.use_count()!=1)continue;
                if(victim==entries_.end() || it->second.age<victim->second.age)victim=it;
            }
            if(victim==entries_.end())return false;
            bytes_-=victim->second.data->size();entries_.erase(victim);
        }
        return true;
    }
    void work() {
        for(;;) {
            job next;
            { std::unique_lock<std::mutex> lock(mutex_);
              changed_.wait(lock,[&]{return stopping_||!jobs_.empty();});
              if(stopping_)return;
              next=std::move(jobs_.front());jobs_.pop_front(); }
            try { get(next.key,next.size,next.read); } catch(...) { /* speculative read is optional */ }
        }
    }
public:
    explicit host_cache(size_t limit,size_t pending_limit=2):limit_(limit),pending_limit_(pending_limit) {
        if(limit_ && pending_limit_)worker_=std::thread([this]{work();});
    }
    ~host_cache() {
        {std::lock_guard<std::mutex> lock(mutex_);stopping_=true;jobs_.clear();}
        changed_.notify_all();if(worker_.joinable())worker_.join();
    }
    handle get(uint64_t key,size_t size,const loader & read) {
        std::shared_ptr<block> data;
        { std::unique_lock<std::mutex> lock(mutex_);
          for(;;) {
            auto it=entries_.find(key);
            if(it==entries_.end())break;
            if(it->second.ready) {it->second.age=++clock_;++it->second.uses;return it->second.data;}
            changed_.wait(lock);
          }
          if(stopping_||!room(size))return {};
          data=std::make_shared<block>(size);
          entries_.emplace(key,entry{data,++clock_,1,false});bytes_+=size; }
        try { read(data->data()); }
        catch(...) {
            {std::lock_guard<std::mutex> lock(mutex_);bytes_-=size;entries_.erase(key);}
            changed_.notify_all();throw;
        }
        {std::lock_guard<std::mutex> lock(mutex_);entries_.at(key).ready=true;}
        changed_.notify_all();return data;
    }
    void prefetch(uint64_t key,size_t size,loader read) {
        std::lock_guard<std::mutex> lock(mutex_);
        if(stopping_||!worker_.joinable()||size>limit_||entries_.count(key)||jobs_.size()>=pending_limit_)return;
        for(const auto & queued:jobs_)if(queued.key==key)return;
        jobs_.push_back({key,size,std::move(read)});changed_.notify_one();
    }
    size_t resident_bytes() {std::lock_guard<std::mutex> lock(mutex_);return bytes_;}
};

// Allocate complete expert slots, within the byte budget. Each layer receives
// its exact-routing minimum, then marginal capacity follows observed demand.
inline std::vector<size_t> partition(const std::vector<size_t> & costs,
        const std::vector<size_t> & maximum,const std::vector<double> & demand,
        size_t minimum,size_t budget) {
    if(costs.size()!=maximum.size()||costs.size()!=demand.size())throw std::invalid_argument("Invalid cache partition");
    std::vector<size_t> slots(costs.size(),minimum);
    for(size_t i=0;i<costs.size();++i) {
        if(!costs[i]||minimum>maximum[i]||minimum>budget/costs[i])throw std::length_error("Cache below routing minimum");
        budget-=minimum*costs[i];
    }
    for(;;) {
        size_t best=costs.size();double score=-1;
        for(size_t i=0;i<costs.size();++i)if(slots[i]<maximum[i] && costs[i]<=budget) {
            double value=std::max(1.0,demand[i])/(double(slots[i]+1)*double(costs[i]));
            if(value>score){score=value;best=i;}
        }
        if(best==costs.size())break;
        ++slots[best];budget-=costs[best];
    }
    return slots;
}
}
