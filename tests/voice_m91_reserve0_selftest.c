#include "../tools/voice_m91_bridge_ring.h"
#include <assert.h>
#include <stdio.h>
#if BRIDGE_RESERVE != 0
#error This test requires BRIDGE_RESERVE=0
#endif
int main(void){
    struct bridge_ring r={0}; uint8_t a[2048],b[2048];
    assert(bridge_render(&r,b,1024)==BRIDGE_START);
    for(unsigned i=0;i<1000;i++){
        for(unsigned j=0;j<sizeof(a);j++)a[j]=(uint8_t)(i*17u+j*31u);
        assert(bridge_push(&r,a,sizeof(a),2046,sizeof(a)));
        assert(bridge_render(&r,b,1024)==BRIDGE_PCM);
        for(unsigned j=0;j<sizeof(b);j++)assert(b[j]==(uint8_t)(i*17u+((j+2046)%2048)*31u));
    }
    assert(r.in==1024000 && r.out==r.in && r.peak==1024);
    assert(bridge_render(&r,b,1024)==BRIDGE_FAULT && r.fault);
    puts("zero reserve exact 1024000 frames; starvation latched");
}
