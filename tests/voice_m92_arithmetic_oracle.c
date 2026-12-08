/* Exact finite arithmetic audit of the actual native active_render.
 * Every possible signed PCM16 difference and every gain, at both
 * extremal translations. Not every pair of PCM16 samples or ring history.
 * No devices, floating point or numerical tolerance. */
#include "../tools/voice_m92_active.h"
#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#ifdef NDEBUG
#error Audit requires assertions
#endif
#if BRIDGE_RESERVE != 0
#error Audit requires zero reserve
#endif
static void put(struct bridge_ring *r,uint64_t n,int32_t x){
    uint32_t q=(uint32_t)(n%BRIDGE_CAP)*2;
    uint16_t bits=(uint16_t)x;
    r->bytes[q]=(uint8_t)bits;r->bytes[q+1]=(uint8_t)(bits>>8);
}
/* Biased unsigned arithmetic, independently of active_render's signed
 * subtraction, signed division and signed addition. */
static uint16_t oracle(int32_t x,int32_t w,uint32_t g){
    uint32_t X=(uint32_t)(x+32768),W=(uint32_t)(w+32768);
    uint32_t d=X<=W?W-X:X-W;
    uint32_t q=(d*g)>>7;
    uint32_t y=X<=W?X+q:X-q;
    assert(y<=65535);
    return (uint16_t)(y^32768u);
}
int main(void){
    /* These inherited header helpers are tested separately. */
    (void)foreground_render;(void)deadline_return;
    struct bridge_ring raw={0},wet={0};
    struct deadline_stats s={0};struct active_stats m={0};
    uint8_t out[2];uint64_t cases=0;
    raw.started=wet.started=true;
    for(int32_t d=-65535;d<=65535;d++){
        for(uint32_t g=0;g<=128;g++){
            for(unsigned edge=0;edge<2;edge++){
                int32_t x=d>=0?(edge?32767-d:-32768):(edge?32767:-32768-d);
                int32_t w=x+d;
                uint64_t n=8191+edge;
                raw.out=wet.out=n;raw.in=wet.in=n+g+1;
                m.gain=g?g-1:0;
                put(&raw,n,x);put(&wet,n,w);
                assert(active_render(&wet,&raw,&s,&m,out,1)==BRIDGE_PCM);
                uint16_t actual=(uint16_t)(out[0]+256u*out[1]);
                assert(actual==oracle(x,w,g));
                int32_t y=actual>=32768u?(int32_t)actual-65536:(int32_t)actual;
                assert(y>=(x<w?x:w) && y<=(x>w?x:w));
                assert(m.gain==g && raw.out==n+1 && wet.out==n+1);
                cases++;
            }
        }
    }
    assert(cases==UINT64_C(33816318) && s.wet_frames==cases && !s.dry_frames);
    for(int32_t x=-32768;x<=32767;x++){
        raw.out=wet.out=wet.in=8192;raw.in=8193;m.gain=0;
        put(&raw,8192,x);
        assert(active_render(&wet,&raw,&s,&m,out,1)==BRIDGE_PCM);
        assert((uint16_t)(out[0]+256u*out[1])==(uint16_t)x);
        assert(raw.out==8193 && wet.out==8192);
    }
    assert(s.dry_frames==65536 && s.dry_blocks==65536);
    for(uint32_t g=1;g<=128;g++){
        raw.out=wet.out=wet.in=8192;raw.in=8193;m.gain=g;
        assert(active_render(&wet,&raw,&s,&m,out,1)==BRIDGE_FAULT);
        assert(raw.out==8192 && wet.out==8192);
    }
    printf("active_render arithmetic: %" PRIu64 " wet cases, 65536 exact dry PCM16 values, 128 invalid missing-wet gains rejected\n",cases);
    return 0;
}
