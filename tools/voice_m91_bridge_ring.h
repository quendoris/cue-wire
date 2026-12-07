#ifndef CUEWIRE_M91_BRIDGE_RING_H
#define CUEWIRE_M91_BRIDGE_RING_H
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#define BRIDGE_CAP 8192u
#ifndef BRIDGE_RESERVE
#define BRIDGE_RESERVE 1024u
#endif
#if BRIDGE_RESERVE < 0 || BRIDGE_RESERVE >= BRIDGE_CAP
#error Invalid bridge reserve
#endif
#define BRIDGE_START_LIMIT 8u
struct bridge_ring {
    uint8_t bytes[2*BRIDGE_CAP];
    uint64_t in,out,peak,start_frames;
    unsigned start_blocks;
    bool started,fault;
};
enum bridge_result { BRIDGE_FAULT=-1, BRIDGE_START=0, BRIDGE_PCM=1 };
static bool bridge_push(struct bridge_ring *r,const uint8_t *src,uint32_t cap,
                        uint32_t offset,uint32_t size)
{
    if(r->fault || !src || !cap || cap%2 || offset%2 || !size || size%2 ||
       size>cap || size/2>BRIDGE_CAP || r->in-r->out>BRIDGE_CAP-size/2 ||
       UINT64_MAX-r->in<size/2){r->fault=true;return false;}
    uint32_t p=offset%cap;
    for(uint32_t i=0;i<size/2;i++){
        uint32_t q=(uint32_t)((r->in+i)%BRIDGE_CAP)*2;
        r->bytes[q]=src[p];r->bytes[q+1]=src[p+1];
        p+=2;if(p==cap)p=0;
    }
    r->in+=size/2;
    if(r->in-r->out>r->peak)r->peak=r->in-r->out;
    return true;
}
static enum bridge_result bridge_render(struct bridge_ring *r,uint8_t *dst,uint32_t n)
{
    if(r->fault || !dst || !n || n>BRIDGE_CAP-BRIDGE_RESERVE){r->fault=true;return BRIDGE_FAULT;}
    uint64_t available=r->in-r->out;
    if(!r->started && available<n+BRIDGE_RESERVE){
        if(r->start_blocks>=BRIDGE_START_LIMIT){r->fault=true;return BRIDGE_FAULT;}
        memset(dst,0,2*n);r->start_frames+=n;r->start_blocks++;
        return BRIDGE_START;
    }
    if(available<n){r->fault=true;return BRIDGE_FAULT;}
    for(uint32_t i=0;i<n;i++){
        uint32_t q=(uint32_t)((r->out+i)%BRIDGE_CAP)*2;
        dst[2*i]=r->bytes[q];dst[2*i+1]=r->bytes[q+1];
    }
    r->out+=n;r->started=true;
    return BRIDGE_PCM;
}
#ifdef CUEWIRE_BRIDGE_SELFTEST
#if BRIDGE_RESERVE != 1024u
#error Original selftest requires default reserve; use reserve selftest for alternatives
#endif
#include <assert.h>
#include <stdio.h>
int main(void)
{
    struct bridge_ring r={0};uint8_t a[2048],b[2048];
    assert(bridge_render(&r,b,1024)==BRIDGE_START);
    for(unsigned i=0;i<sizeof(b);i++)assert(b[i]==0);
    for(unsigned block=0;block<1000;block++){
        for(unsigned i=0;i<sizeof(a);i++)a[i]=(uint8_t)(block*17u+i*31u);
        assert(bridge_push(&r,a,sizeof(a),2046,sizeof(a)));
        if(!block)continue;
        assert(bridge_render(&r,b,1024)==BRIDGE_PCM);
        for(unsigned i=0;i<sizeof(b);i++)assert(b[i]==(uint8_t)((block-1)*17u+((i+2046)%2048)*31u));
    }
    assert(r.in==1024000 && r.out==1022976 && r.peak==2048);
    assert(bridge_render(&r,b,1024)==BRIDGE_PCM);
    assert(bridge_render(&r,b,1024)==BRIDGE_FAULT && r.fault);
    assert(!bridge_push(&r,a,sizeof(a),0,sizeof(a)));
    memset(&r,0,sizeof(r));
    for(unsigned i=0;i<8;i++)assert(bridge_render(&r,b,1024)==BRIDGE_START);
    assert(bridge_render(&r,b,1024)==BRIDGE_FAULT && r.start_frames==8192);
    memset(&r,0,sizeof(r));
    for(unsigned i=0;i<8;i++)assert(bridge_push(&r,a,sizeof(a),0,sizeof(a)));
    assert(!bridge_push(&r,a,sizeof(a),0,2) && r.in==8192);
    memset(&r,0,sizeof(r));assert(!bridge_push(&r,a,sizeof(a),1,2));
    memset(&r,0,sizeof(r));assert(!bridge_push(&r,a,sizeof(a),0,2049));
    puts("M9.1c bridge ring selftest: OK");return 0;
}
#endif
#endif
