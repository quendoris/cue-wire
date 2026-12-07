#ifndef CUEWIRE_M92_STARTUP_H
#define CUEWIRE_M92_STARTUP_H
#include "voice_m91_deadline.h"
/* Foreground only: anchor the initial publication coordinate to raw
 * sample lead, not the size of the first consumer request. */
#define M92_RAW_LEAD 3072u
#define M92_START_FRAMES 8192u
#define M92_START_CALLS 128u
static enum bridge_result foreground_render(struct bridge_ring *wet,
        struct bridge_ring *raw,struct deadline_stats *s,uint8_t *dst,uint32_t n)
{
    if(raw->started)return deadline_render(wet,raw,s,dst,n);
    if(raw->fault || wet->fault || !dst || !n || n>BRIDGE_CAP-M92_RAW_LEAD ||
       wet->in>raw->in || raw->out || wet->out || wet->started)return BRIDGE_FAULT;
    if(raw->in>=n+M92_RAW_LEAD && wet->in>=n+BRIDGE_RESERVE)
        return deadline_render(wet,raw,s,dst,n);
    if(wet->start_blocks>=M92_START_CALLS || wet->start_frames>M92_START_FRAMES ||
       n>M92_START_FRAMES-wet->start_frames){wet->fault=true;return BRIDGE_FAULT;}
    memset(dst,0,2*n);wet->start_frames+=n;wet->start_blocks++;
    return BRIDGE_START;
}
#ifdef CUEWIRE_M92_STARTUP_SELFTEST
#include <assert.h>
#include <stdio.h>
#if BRIDGE_RESERVE != 0
#error Foreground test requires zero reserve
#endif
static uint8_t sample_byte(uint64_t j){return (uint8_t)(j*31u+j/1021u*17u);}
static void add_raw(struct bridge_ring *r,uint32_t n){
    uint8_t b[2048];assert(n<=1024);
    for(uint32_t j=0;j<2*n;j++)b[j]=sample_byte(2*r->in+j);
    assert(bridge_push(r,b,2*n,0,2*n));
}
static void catch_up(struct bridge_ring *w,struct bridge_ring *r,struct deadline_stats *s,uint64_t end){
    while(w->in<end){
        uint32_t n=end-w->in>512?512:(uint32_t)(end-w->in);
        uint8_t b[1024];for(uint32_t j=0;j<2*n;j++)b[j]=sample_byte(2*w->in+j);
        assert(deadline_return(w,r,s,b,n));
    }
}
static enum bridge_result check_render(struct bridge_ring *w,struct bridge_ring *r,struct deadline_stats *s,uint32_t n){
    uint8_t b[2048];uint64_t a=r->out;assert(n<=1024);
    enum bridge_result v=foreground_render(w,r,s,b,n);
    if(v==BRIDGE_PCM){assert(r->out==a+n);for(uint32_t j=0;j<2*n;j++)assert(b[j]==sample_byte(2*a+j));}
    if(v==BRIDGE_START){assert(r->out==a);for(uint32_t j=0;j<2*n;j++)assert(b[j]==0);}
    return v;
}
int main(void){
    const uint32_t sizes[]={256,512,1024};
    for(unsigned initial=0;initial<3;initial++){
        struct bridge_ring w={0},r={0};struct deadline_stats s={0};
        for(unsigned i=0;i<3000;i++){
            uint32_t n=i<32?sizes[initial]:sizes[i%3];bool started=r.started;
            enum bridge_result v=check_render(&w,&r,&s,n);assert(v!=BRIDGE_FAULT);
            if(v==BRIDGE_PCM && !started)assert(r.in-r.out>=M92_RAW_LEAD);
            add_raw(&r,n);catch_up(&w,&r,&s,r.in>2304?r.in-2304:0);
        }
        assert(r.started && s.dry_frames==0 && s.wet_frames==r.out);
        printf("initial %u: %llu exact frames, zero bypass, startup %llu frames\n",sizes[initial],(unsigned long long)r.out,(unsigned long long)w.start_frames);
    }
    struct bridge_ring w={0},r={0};struct deadline_stats s={0};
    for(unsigned i=0;i<4;i++)add_raw(&r,1024);
    catch_up(&w,&r,&s,1024);assert(check_render(&w,&r,&s,1024)==BRIDGE_PCM);
    assert(check_render(&w,&r,&s,1024)==BRIDGE_PCM && s.dry_frames==1024);
    catch_up(&w,&r,&s,4096);assert(s.discarded_return_frames==1024);
    assert(check_render(&w,&r,&s,1024)==BRIDGE_PCM && s.wet_frames==2048);
    memset(&w,0,sizeof(w));memset(&r,0,sizeof(r));memset(&s,0,sizeof(s));
    for(unsigned i=0;i<32;i++)assert(check_render(&w,&r,&s,256)==BRIDGE_START);
    assert(check_render(&w,&r,&s,256)==BRIDGE_FAULT && w.fault && w.start_frames==8192);
    memset(&w,0,sizeof(w));memset(&r,0,sizeof(r));memset(&s,0,sizeof(s));
    uint8_t b[2];for(unsigned i=0;i<128;i++)assert(foreground_render(&w,&r,&s,b,1)==BRIDGE_START);
    assert(foreground_render(&w,&r,&s,b,1)==BRIDGE_FAULT && w.fault);
    puts("foreground startup: bounded waits, exact late bypass and recovery passed");return 0;
}
#endif
#endif
