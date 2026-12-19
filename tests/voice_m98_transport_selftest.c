/* Saturate an actual nonblocking capture pipe. No PipeWire or devices. */
#define _GNU_SOURCE
#include <assert.h>
#include <fcntl.h>
#include <stdio.h>
#include <signal.h>
#include "../tools/voice_m92_active.h"
#include "../tools/voice_m98_transport.h"

static uint8_t sample(uint64_t i){return (uint8_t)(i*13u+i/197u);}
static uint64_t read_le(const uint8_t *p,unsigned n){
    uint64_t v=0;
    for(unsigned j=0;j<n;j++)v|=(uint64_t)p[j]<<(j*8);
    return v;
}
static void test_lag(unsigned quantum,unsigned pause){
    int fds[2];assert(pipe2(fds,O_NONBLOCK)==0);
    assert(fcntl(fds[1],F_SETPIPE_SZ,8192)==8192);
    struct bridge_ring wet={0},raw={0};
    struct deadline_stats stats={0};
    struct active_stats m={0};
    struct acoustic_link link={0};
    uint8_t data[2048],out[2048],h[16],p[1024];
    uint64_t after=0;
    for(unsigned block=0;block<300;block++){
        uint32_t n=block<60?quantum:256u<<(block%3);
        for(unsigned j=0;j<2*n;j++)data[j]=sample(raw.in*2+j);
        assert(bridge_push(&raw,data,2*n,0,2*n));
        assert(acoustic_flush(fds[1],&link,&raw));
        if((block>=pause && (block<140 || block>=140+pause))){
            for(;;){
                ssize_t k=read(fds[0],h,sizeof h);
                if(k<0){assert(errno==EAGAIN);break;}
                assert(k==16);
                uint32_t size=(uint32_t)read_le(h+4,4);
                uint64_t a=read_le(h+8,8);
                if(!memcmp(h,"CWR1",4)){
                    assert(size==0);
                    assert(!acoustic_ack(&link,&wet,&raw,a+1));
                    assert(acoustic_ack(&link,&wet,&raw,a));
                    assert(!acoustic_ack(&link,&wet,&raw,a));
                }else{
                    assert(!memcmp(h,"CWP1",4) && size<=512 && a==wet.in);
                    assert(read(fds[0],p,2*size)==(ssize_t)(2*size));
                    for(unsigned j=0;j<2*size;j++)assert(p[j]==sample(2*a+j));
                    assert(deadline_return(&wet,&raw,&stats,p,size));
                }
            }
        }
        uint64_t a=raw.out;
        enum bridge_result r=active_render(&wet,&raw,&stats,&m,out,n);
        assert(r!=BRIDGE_FAULT);
        if(r==BRIDGE_PCM){
            for(unsigned j=0;j<2*n;j++)assert(out[j]==sample(2*a+j));
            if(block>260 && wet.in>=raw.out)after++;
        }
    }
    assert(link.pressure && link.resets>=2 && link.skipped && stats.dry_frames);
    assert(!link.reset_to && !link.write_errno && after>20);
    assert(stats.dry_frames+stats.wet_frames==raw.out);
    assert(stats.wet_frames+stats.discarded_return_frames+link.skipped==wet.out);
    printf("q=%u: %llu continuous frames, %llu resets, %llu pressure events, exact bytes\n",
           quantum,(unsigned long long)raw.out,(unsigned long long)link.resets,
           (unsigned long long)link.pressure);
    close(fds[0]);
    assert(acoustic_write(fds[1],&link,h,sizeof h)<0 && link.write_errno==EPIPE);
    close(fds[1]);
}
int main(void){
    signal(SIGPIPE,SIG_IGN);
    struct bridge_ring w={0},r={0};struct deadline_stats stats={0};uint8_t buf[8];
    assert(foreground_render(&w,&r,&stats,buf,4)==BRIDGE_START);
    test_lag(256,48);test_lag(512,48);test_lag(1024,48);return 0;
}
