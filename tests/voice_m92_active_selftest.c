#include "../tools/voice_m92_active.h"
#include <assert.h>
#include <stdio.h>
static void fill(struct bridge_ring *r,uint32_t n,int16_t v){
    uint8_t b[2048];assert(n<=1024);
    for(uint32_t i=0;i<n;i++){b[2*i]=(uint8_t)v;b[2*i+1]=(uint8_t)((uint16_t)v>>8);}
    assert(bridge_push(r,b,2*n,0,2*n));
}
static void ret(struct bridge_ring *w,struct bridge_ring *r,struct deadline_stats *s,uint32_t n,int16_t v){
    uint8_t b[1024];assert(n<=512);
    for(uint32_t i=0;i<n;i++){b[2*i]=(uint8_t)v;b[2*i+1]=(uint8_t)((uint16_t)v>>8);}
    assert(deadline_return(w,r,s,b,n));
}
int main(void){
    struct bridge_ring w={0},r={0};struct deadline_stats s={0};struct active_stats m={0};uint8_t b[2048];
    assert(foreground_render(&w,&r,&s,b,256)==BRIDGE_START);memset(&w,0,sizeof(w));
    assert(active_render(&w,&r,&s,&m,b,256)==BRIDGE_START);
    for(int i=0;i<4;i++)fill(&r,1024,-32768);
    ret(&w,&r,&s,512,32767);ret(&w,&r,&s,512,32767);
    assert(active_render(&w,&r,&s,&m,b,1024)==BRIDGE_PCM);
    int32_t prev=-32768;
    for(unsigned i=0;i<1024;i++){
        uint32_t u=b[2*i]+256u*b[2*i+1];int32_t y=u>=32768?(int32_t)u-65536:(int32_t)u;
        uint32_t g=i+1<128?i+1:128;if(1023-i<g)g=1023-i;
        assert(y==-32768+65535*(int32_t)g/128);assert(y-prev<=512 && prev-y<=512);prev=y;
    }
    assert(prev==-32768 && m.gain==0);
    assert(active_render(&w,&r,&s,&m,b,512)==BRIDGE_PCM && s.dry_frames==512);
    ret(&w,&r,&s,512,32767);assert(s.discarded_return_frames==512);
    for(int i=0;i<1000;i++){
        fill(&r,512,-32768);ret(&w,&r,&s,256,32767);
        assert(active_render(&w,&r,&s,&m,b,512)==BRIDGE_PCM);
        assert(b[1022]==0 && b[1023]==128 && m.gain==0);
        ret(&w,&r,&s,256,32767);
    }
    assert(r.out==513536 && s.wet_frames+s.dry_frames==r.out);
    assert(s.dry_frames==256512 && s.discarded_return_frames==s.dry_frames);
    assert(w.out==w.in && w.out==r.out);
    assert(active_render(&w,&r,&s,&m,b,1024)==BRIDGE_PCM);
    assert(active_render(&w,&r,&s,&m,b,1024)==BRIDGE_PCM);
    assert(active_render(&w,&r,&s,&m,b,1024)==BRIDGE_FAULT && s.raw_fault);
    puts("active fade: 513536 frames, 1001 misses, exact coordinates and bounded correction gain");return 0;
}
