#ifndef CUEWIRE_M98_TRANSPORT_H
#define CUEWIRE_M98_TRANSPORT_H
#include "voice_m91_deadline.h"
#include <errno.h>
#include <unistd.h>

/* The raw playback cursor is authoritative. Capture never waits for the
 * optional acoustic worker. Keep the next unsent coordinate in the raw
 * ring, and explicitly abandon expired work after a prolonged stall.
 * Only one reset may be outstanding. No allocation or waiting in callbacks. */
struct acoustic_link {
    uint64_t submitted, reset_to, pressure, resets, skipped, packets;
    int write_errno;
    void *context;
    ssize_t (*post)(void *,const uint8_t *,size_t);
};
static int acoustic_write(int fd,struct acoustic_link *link,
                          const uint8_t *packet,size_t bytes)
{
    ssize_t written=link->post?link->post(link->context,packet,bytes):write(fd,packet,bytes);
    if(written==(ssize_t)bytes)return 1;
    if(written<0 && (errno==EAGAIN || errno==EWOULDBLOCK || errno==EINTR)){
        link->pressure++;
        return 0;
    }
    link->write_errno=written<0?errno:EIO;
    return -1;
}
static bool acoustic_flush(int fd,struct acoustic_link *link,const struct bridge_ring *raw)
{
    if(link->submitted>raw->in || raw->out>raw->in || raw->fault)return false;
    if(link->reset_to)return true;
    if(link->submitted<raw->out &&
       (raw->out-link->submitted>1024 || raw->in-link->submitted>BRIDGE_CAP)){
        /* The complete gap has already been published, dry or corrected.
         * Resume from the oldest *unpublished* sample after the echo. */
        uint8_t reset[16]={'C','W','R','1'};
        for(unsigned j=0;j<8;j++)reset[8+j]=(uint8_t)(raw->out>>(8*j));
        int r=acoustic_write(fd,link,reset,sizeof(reset));
        if(r>0)link->reset_to=raw->out;
        return r>=0;
    }
    if(raw->in-link->submitted>BRIDGE_CAP)return false;
    for(unsigned packet_no=0;packet_no<8 && link->submitted<raw->in;packet_no++){
        uint64_t a=link->submitted,remaining=raw->in-a;
        uint32_t n=remaining>512?512:(uint32_t)remaining;
        uint8_t packet[1040]={'C','W','P','1'};
        for(unsigned j=0;j<4;j++)packet[4+j]=(uint8_t)(n>>(8*j));
        for(unsigned j=0;j<8;j++)packet[8+j]=(uint8_t)(a>>(8*j));
        for(uint32_t j=0;j<n;j++){
            uint32_t i=(uint32_t)((a+j)%BRIDGE_CAP)*2;
            packet[16+2*j]=raw->bytes[i];packet[17+2*j]=raw->bytes[i+1];
        }
        int r=acoustic_write(fd,link,packet,16+2*n);
        if(r<=0)return r==0;
        link->submitted+=n;link->packets++;
    }
    return true;
}
static bool acoustic_ack(struct acoustic_link *link,struct bridge_ring *wet,
                         const struct bridge_ring *raw,uint64_t a)
{
    if(!a || a!=link->reset_to || a>raw->out || a<=link->submitted ||
       wet->in>link->submitted || wet->in!=wet->out)return false;
    link->skipped+=a-wet->in;
    wet->in=wet->out=link->submitted=a;
    link->reset_to=0;link->resets++;
    return true;
}
#endif
