/* Real in-process transport, no audio devices or artificial clock deadlines. */
#define _POSIX_C_SOURCE 200809L
#include "../tools/cuewire_dsp_worker.h"
#include "../tools/voice_m92_active.h"
#include "../tools/voice_m98_transport.h"
#include <assert.h>
#include <stdio.h>
#include <time.h>

static uint64_t little(const uint8_t *p,unsigned n){
    uint64_t v=0;
    for(unsigned i=0;i<n;i++)v|=(uint64_t)p[i]<<(8*i);
    return v;
}
static void drain(struct acoustic_link *link,struct bridge_ring *wet,
                  struct bridge_ring *raw,struct deadline_stats *stats){
    uint8_t data[4096];
    for(;;){
        ssize_t count=cw_worker_read(link->context,data,sizeof data);
        if(count<0){assert(errno==EAGAIN);return;}
        assert(count>0);
        for(ssize_t pos=0;pos<count;){
            const uint8_t *p=data+pos;
            assert(pos+16<=count);
            uint32_t n=(uint32_t)little(p+4,4);
            uint64_t a=little(p+8,8);
            if(!memcmp(p,"CWR1",4)){
                assert(!n && acoustic_ack(link,wet,raw,a));
            }else{
                assert(!memcmp(p,"CWP1",4) && a==wet->in && n==CW_TILE);
                assert(pos+16+2*n<=count && a+n<=link->submitted);
                assert(deadline_return(wet,raw,stats,p+16,n));
            }
            pos+=16+2*n;
        }
    }
}
static void pressure(void){
    struct acoustic_link link={.context=cw_worker_start(),.post=cw_worker_post};
    assert(link.context);
    struct bridge_ring raw={0},wet={0};
    struct deadline_stats stats={0};
    struct active_stats m={0};
    uint8_t in[1024],out[1024];
    assert(foreground_render(&wet,&raw,&stats,out,512)==BRIDGE_START);
    for(unsigned i=0;i<180;i++){
        /* Constant DC within each block plus a small ramp. Below threshold,
         * so every single returned sample must be byte-exact even after reset. */
        for(unsigned j=0;j<512;j++){
            in[2*j]=(uint8_t)((raw.in+j)%11);
            in[2*j+1]=0;
        }
        assert(bridge_push(&raw,in,sizeof in,0,sizeof in));
        assert(acoustic_flush(-1,&link,&raw));
        if(i>=100){
            /* The test deliberately stopped draining the first 100 blocks.
             * Give the worker time to acknowledge a discontinuity. */
            for(;;){
                drain(&link,&wet,&raw,&stats);
                if(!link.reset_to && wet.in+2048>=link.submitted)break;
                nanosleep(&(struct timespec){.tv_nsec=200000},NULL);
            }
        }
        uint64_t a=raw.out;
        enum bridge_result result=active_render(&wet,&raw,&stats,&m,out,512);
        assert(result!=BRIDGE_FAULT);
        if(result==BRIDGE_PCM)for(unsigned j=0;j<512;j++)
            assert(out[2*j]==(a+j)%11 && !out[2*j+1]);
    }
    assert(link.pressure && link.resets && link.skipped && !link.reset_to);
    assert(stats.wet_frames>8192 && stats.dry_frames>8192);
    assert(stats.wet_frames+stats.dry_frames==raw.out);
    assert(stats.wet_frames+stats.discarded_return_frames+link.skipped==wet.out);
    struct cw_dsp_stats d;
    assert(cw_worker_stop(link.context,&d) && d.emitted>8192 && !d.changed);
    printf("native: %llu continuous frames, pressure, dry fallback, reset and recovery\n",
           (unsigned long long)raw.out);
}
static void shutdown_test(void){
    struct cw_dsp_stats d;
    struct cw_worker *w=cw_worker_start();
    assert(w && cw_worker_stop(w,&d) && !d.received);
    w=cw_worker_start();
    assert(w);
    uint8_t p[1040]={'C','W','P','1',0,2};
    for(uint64_t a=0;;a+=512){
        for(unsigned j=0;j<8;j++)p[8+j]=(uint8_t)(a>>(8*j));
        if(cw_worker_post(w,p,sizeof p)<0){assert(errno==EAGAIN);break;}
    }
    nanosleep(&(struct timespec){.tv_nsec=10000000},NULL);
    assert(cw_worker_stop(w,&d));
    w=cw_worker_start();
    assert(w);
    p[8]=1;
    assert(cw_worker_post(w,p,sizeof p)==sizeof p);
    while(cw_worker_read(w,p,sizeof p)<0 && errno==EAGAIN)
        nanosleep(&(struct timespec){.tv_nsec=200000},NULL);
    assert(errno==EPIPE && !cw_worker_stop(w,&d));
}
int main(void){
    alarm(15);
    pressure();
    shutdown_test();
    return 0;
}
