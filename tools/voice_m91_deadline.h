#ifndef CUEWIRE_M91_DEADLINE_H
#define CUEWIRE_M91_DEADLINE_H
#include "voice_m91_bridge_ring.h"
struct deadline_stats {
    uint64_t wet_frames,dry_frames,dry_blocks,discarded_return_frames;
    bool mismatch,raw_fault;
};
/* Returned cursor stays independent of publication. Never replay a late prefix. */
static void deadline_trim(struct bridge_ring *wet,const struct bridge_ring *raw,
                          struct deadline_stats *s)
{
    uint64_t end=raw->out<wet->in?raw->out:wet->in;
    if(end>wet->out){s->discarded_return_frames+=end-wet->out;wet->out=end;}
}
static bool deadline_return(struct bridge_ring *wet,const struct bridge_ring *raw,
                            struct deadline_stats *s,const uint8_t *pcm,uint32_t n)
{
    if(!n || n>512 || wet->in>raw->in || n>raw->in-wet->in)return false;
    if(!bridge_push(wet,pcm,2*n,0,2*n))return false;
    deadline_trim(wet,raw,s);return true;
}
/* Dry-validation only: returned E bytes must equal the original bytes.
 * Start on the old wet threshold; after startup choose one whole block.
 */
static enum bridge_result deadline_render(struct bridge_ring *wet,struct bridge_ring *raw,
                    struct deadline_stats *s,uint8_t *dst,uint32_t n)
{
    if(raw->fault || wet->fault || !dst || !n || n>BRIDGE_CAP-BRIDGE_RESERVE ||
       wet->in>raw->in || wet->out!=(raw->out<wet->in?raw->out:wet->in))return BRIDGE_FAULT;
    if(!raw->started && wet->in-wet->out<n+BRIDGE_RESERVE)
        return bridge_render(wet,dst,n);
    if(raw->in-raw->out<n){s->raw_fault=true;return BRIDGE_FAULT;}
    if(wet->in>=raw->out+n){
        if(bridge_render(wet,dst,n)!=BRIDGE_PCM)return BRIDGE_FAULT;
        for(uint32_t j=0;j<n;j++){
            uint32_t q=(uint32_t)((raw->out+j)%BRIDGE_CAP)*2;
            if(dst[2*j]!=raw->bytes[q] || dst[2*j+1]!=raw->bytes[q+1]){
                s->mismatch=true;return BRIDGE_FAULT;
            }
        }
        raw->out+=n;raw->started=true;s->wet_frames+=n;
    }else{
        if(!raw->started || bridge_render(raw,dst,n)!=BRIDGE_PCM)return BRIDGE_FAULT;
        s->dry_frames+=n;s->dry_blocks++;
        deadline_trim(wet,raw,s);
    }
    return BRIDGE_PCM;
}
#ifdef CUEWIRE_DEADLINE_SELFTEST
#include <assert.h>
#include <stdio.h>
#if BRIDGE_RESERVE != 0
#error Test requires zero reserve
#endif
static uint8_t expected(uint64_t j){return (uint8_t)(j*31u+j/1021u*17u);}
static void produce(struct bridge_ring *raw,uint32_t n){
    uint8_t b[2048];assert(n<=1024);
    for(uint32_t j=0;j<2*n;j++)b[j]=expected(2*raw->in+j);
    assert(bridge_push(raw,b,2*n,0,2*n));
}
static void returned(struct bridge_ring *wet,struct bridge_ring *raw,struct deadline_stats *s,uint32_t n){
    uint8_t b[1024];assert(n<=512);
    for(uint32_t j=0;j<2*n;j++)b[j]=expected(2*wet->in+j);
    assert(deadline_return(wet,raw,s,b,n));
}
static void render(struct bridge_ring *wet,struct bridge_ring *raw,struct deadline_stats *s,uint32_t n){
    uint8_t b[2048];uint64_t a=raw->out;assert(n<=1024);
    assert(deadline_render(wet,raw,s,b,n)==BRIDGE_PCM);
    for(uint32_t j=0;j<2*n;j++)assert(b[j]==expected(2*a+j));
    assert(raw->out==a+n);
}
int main(void){
    struct bridge_ring wet={0},raw={0};struct deadline_stats s={0};uint8_t b[1024];
    assert(deadline_render(&wet,&raw,&s,b,512)==BRIDGE_START && raw.out==0);
    produce(&raw,512);returned(&wet,&raw,&s,512);render(&wet,&raw,&s,512);
    for(unsigned i=0;i<1000;i++){
        produce(&raw,512);returned(&wet,&raw,&s,256);render(&wet,&raw,&s,512);
        assert(wet.in+256==raw.out);
        returned(&wet,&raw,&s,256);
        produce(&raw,1024);returned(&wet,&raw,&s,512);returned(&wet,&raw,&s,512);
        render(&wet,&raw,&s,1024);
    }
    assert(raw.out==1536512 && raw.in==raw.out && wet.in==raw.out);
    assert(s.dry_frames==512000 && s.wet_frames==1024512 && s.dry_blocks==1000);
    assert(s.discarded_return_frames==s.dry_frames);
    assert(deadline_render(&wet,&raw,&s,b,512)==BRIDGE_FAULT && s.raw_fault);
    memset(&wet,0,sizeof(wet));memset(&raw,0,sizeof(raw));memset(&s,0,sizeof(s));
    produce(&raw,512);memset(b,0,sizeof(b));assert(deadline_return(&wet,&raw,&s,b,512));
    assert(deadline_render(&wet,&raw,&s,b,512)==BRIDGE_FAULT && s.mismatch && raw.out==0);
    puts("deadline selftest: 1536512 exact frames, 1000 dry substitutions, late-prefix discard, mismatch and raw starvation rejected");
    return 0;
}
#endif
#endif
