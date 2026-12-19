#ifndef CUEWIRE_M92_ACTIVE_H
#define CUEWIRE_M92_ACTIVE_H
#include "voice_m92_startup.h"
#define M92_FADE 128u
struct active_stats { uint32_t gain; uint64_t changed, tapered; };
static int32_t active_read(const struct bridge_ring *r,uint64_t a){
    uint32_t q=(uint32_t)(a%BRIDGE_CAP)*2;
    uint32_t v=r->bytes[q]+256u*r->bytes[q+1];
    return v>=32768u?(int32_t)v-65536:(int32_t)v;
}
static enum bridge_result active_render(struct bridge_ring *wet,struct bridge_ring *raw,
        struct deadline_stats *s,struct active_stats *m,uint8_t *dst,uint32_t n){
    if(raw->fault || wet->fault || !dst || !n || n>BRIDGE_CAP-M92_RAW_LEAD ||
       wet->in>raw->in || wet->out!=(raw->out<wet->in?raw->out:wet->in) || m->gain>M92_FADE)
        return BRIDGE_FAULT;
    /* The microphone timeline can start while correction warms up. */
    if(!raw->started && raw->in<n+M92_RAW_LEAD){
        if(wet->start_blocks>=M92_START_CALLS || wet->start_frames>M92_START_FRAMES ||
           n>M92_START_FRAMES-wet->start_frames){wet->fault=true;return BRIDGE_FAULT;}
        memset(dst,0,2*n);wet->start_frames+=n;wet->start_blocks++;return BRIDGE_START;
    }
    if(raw->in-raw->out<n){s->raw_fault=true;return BRIDGE_FAULT;}
    bool missed=false;
    for(uint32_t j=0;j<n;j++){
        uint64_t a=raw->out;
        int32_t x=active_read(raw,a),y=x;
        if(a<wet->in){
            uint64_t remaining=wet->in-a-1;
            uint32_t g=m->gain<M92_FADE?m->gain+1:M92_FADE;
            if(remaining<g)g=(uint32_t)remaining;
            m->gain=g;
            y=x+(active_read(wet,a)-x)*(int32_t)g/(int32_t)M92_FADE;
            if(g<M92_FADE)m->tapered++;
            if(y!=x)m->changed++;
            wet->out++;s->wet_frames++;
        }else{
            if(m->gain)return BRIDGE_FAULT;
            s->dry_frames++;missed=true;
        }
        uint16_t u=(uint16_t)y;dst[2*j]=(uint8_t)u;dst[2*j+1]=(uint8_t)(u>>8);
        raw->out++;
    }
    raw->started=wet->started=true;
    if(missed)s->dry_blocks++;
    return BRIDGE_PCM;
}
#endif
