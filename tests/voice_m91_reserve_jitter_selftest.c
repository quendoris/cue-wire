#include "../tools/voice_m91_bridge_ring.h"
#include <assert.h>
#include <stdio.h>
#if BRIDGE_RESERVE != 0 && BRIDGE_RESERVE != 256
#error Test requires reserve 0 or 256
#endif
static uint8_t expected(uint64_t byte){return (uint8_t)((byte*31u+byte/1021u*17u)%256u);}
static void produce(struct bridge_ring *r,uint32_t n)
{
    uint8_t src[1536];
    assert(n<=768);
    for(uint32_t j=0;j<2*n;j++)src[j]=expected(2*r->in+j);
    assert(bridge_push(r,src,2*n,0,2*n));
}
static enum bridge_result consume(struct bridge_ring *r)
{
    uint8_t dst[1024];uint64_t a=r->out;
    enum bridge_result status=bridge_render(r,dst,512);
    if(status==BRIDGE_PCM){
        for(uint32_t j=0;j<sizeof(dst);j++)assert(dst[j]==expected(2*a+j));
        assert(r->out==a+512);
    }else{
        assert(r->out==a);
        if(status==BRIDGE_START)for(uint32_t j=0;j<sizeof(dst);j++)assert(dst[j]==0);
    }
    return status;
}
int main(void)
{
    struct bridge_ring r={0};
    produce(&r,512);
#if BRIDGE_RESERVE == 0
    assert(consume(&r)==BRIDGE_PCM);
    produce(&r,256);
    assert(r.in-r.out==256);
    assert(consume(&r)==BRIDGE_FAULT && r.fault && r.out==512);
    puts("reserve 0: expected 256-frame starvation reproduced");
#else
    assert(consume(&r)==BRIDGE_START);
    produce(&r,256);
    assert(r.in-r.out==768);
    assert(consume(&r)==BRIDGE_PCM);
    for(unsigned i=0;i<1000;i++){
        produce(&r,768);assert(consume(&r)==BRIDGE_PCM);
        produce(&r,256);assert(consume(&r)==BRIDGE_PCM);
    }
    assert(r.out==1024512 && r.in-r.out==256 && r.peak==1024);
    assert(r.start_frames==512 && r.start_blocks==1);
    assert(consume(&r)==BRIDGE_FAULT && r.fault);
    puts("reserve 256: 1024512 exact frames under alternating return batches; final starvation latched");
#endif
    return 0;
}
