/* In-process transport for the existing deadline bridge. Each queue has
 * exactly one writer and one reader. Only the DSP thread may wait. */
#define _POSIX_C_SOURCE 200809L
#include "cuewire_dsp_worker.h"
#include <errno.h>
#include <pthread.h>
#include <semaphore.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>

enum { SLOTS=16, MAX_PACKET=16+2*512, RETURN_PACKET=16+2*CW_TILE };
struct packet {size_t n;uint8_t bytes[MAX_PACKET];};
struct queue {
    struct packet slots[SLOTS];
    sem_t space,items;
    unsigned head,tail;
};
struct cw_worker {
    struct queue input,output;
    pthread_t thread;
    atomic_bool quit,failed;
    struct cw_dsp *dsp;
    struct cw_dsp_stats total;
    uint64_t origin;
};
static bool init_queue(struct queue *q){
    if(sem_init(&q->space,0,SLOTS))return false;
    if(!sem_init(&q->items,0,0))return true;
    sem_destroy(&q->space);
    return false;
}
static void destroy_queue(struct queue *q){
    sem_destroy(&q->space);
    sem_destroy(&q->items);
}
static void put(struct queue *q,const uint8_t *bytes,size_t n){
    struct packet *p=&q->slots[q->tail%SLOTS];
    p->n=n;
    memcpy(p->bytes,bytes,n);
    q->tail=(q->tail+1)%SLOTS;
    sem_post(&q->items);
}
static size_t take(struct queue *q,uint8_t *bytes){
    const struct packet *p=&q->slots[q->head%SLOTS];
    size_t n=p->n;
    memcpy(bytes,p->bytes,n);
    q->head=(q->head+1)%SLOTS;
    sem_post(&q->space);
    return n;
}
ssize_t cw_worker_post(void *opaque,const uint8_t *packet,size_t bytes){
    struct cw_worker *w=opaque;
    if(bytes<16 || bytes>MAX_PACKET){errno=EINVAL;return -1;}
    if(atomic_load(&w->failed)){errno=EPIPE;return -1;}
    if(sem_trywait(&w->input.space))return -1;
    put(&w->input,packet,bytes);
    return (ssize_t)bytes;
}
ssize_t cw_worker_read(struct cw_worker *w,uint8_t *data,size_t limit){
    if(limit<RETURN_PACKET){errno=EINVAL;return -1;}
    if(atomic_load(&w->failed)){errno=EPIPE;return -1;}
    size_t n=0;
    while(limit-n>=RETURN_PACKET){
        if(sem_trywait(&w->output.items))return n?(ssize_t)n:-1;
        n+=take(&w->output,data+n);
    }
    return (ssize_t)n;
}
static bool wait_slot(struct cw_worker *w,sem_t *sem){
    while(sem_wait(sem))if(errno!=EINTR)return false;
    return !atomic_load(&w->quit);
}
static bool send_return(struct cw_worker *w,const uint8_t *p,size_t bytes){
    if(bytes>RETURN_PACKET || !wait_slot(w,&w->output.space))return false;
    put(&w->output,p,bytes);
    return true;
}
static bool emit_tile(void *opaque,uint64_t a,const int16_t *pcm,size_t n){
    struct cw_worker *w=opaque;
    if(n!=CW_TILE)return false;
    uint8_t p[RETURN_PACKET]={'C','W','P','1'};
    a+=w->origin;
    for(unsigned i=0;i<4;i++)p[4+i]=(uint8_t)(n>>(8*i));
    for(unsigned i=0;i<8;i++)p[8+i]=(uint8_t)(a>>(8*i));
    for(size_t i=0;i<n;i++){
        p[16+i*2]=(uint8_t)pcm[i];
        p[17+i*2]=(uint8_t)((uint16_t)pcm[i]>>8);
    }
    return send_return(w,p,sizeof p);
}
static void accumulate(struct cw_worker *w){
    struct cw_dsp_stats s=cw_dsp_stats(w->dsp);
    w->total.received+=s.received;
    w->total.emitted+=s.emitted;
    w->total.onsets+=s.onsets;
    w->total.active_tiles+=s.active_tiles;
    w->total.weighted+=s.weighted;
    w->total.changed+=s.changed;
    w->total.peaks+=s.peaks;
}
static bool consume(struct cw_worker *w,const uint8_t *p,size_t bytes){
    uint32_t n=0;
    uint64_t a=0,end=w->origin+cw_dsp_stats(w->dsp).received;
    for(unsigned i=0;i<4;i++)n|=(uint32_t)p[4+i]<<(8*i);
    for(unsigned i=0;i<8;i++)a|=(uint64_t)p[8+i]<<(8*i);
    if(!memcmp(p,"CWR1",4)){
        if(n || bytes!=16 || a<=end)return false;
        accumulate(w);
        cw_dsp_reset(w->dsp);
        w->origin=a;
        return send_return(w,p,bytes);
    }
    if(memcmp(p,"CWP1",4) || !n || n>512 || bytes!=16+2*n ||
       a!=end || a>UINT64_MAX-n)return false;
    int16_t pcm[512];
    for(unsigned i=0;i<n;i++)pcm[i]=(int16_t)(p[16+2*i]|(unsigned)p[17+2*i]<<8);
    return cw_dsp_feed(w->dsp,pcm,n,emit_tile,w);
}
static void *process(void *opaque){
    struct cw_worker *w=opaque;
    while(wait_slot(w,&w->input.items)){
        uint8_t p[MAX_PACKET];
        size_t n=take(&w->input,p);
        if(!consume(w,p,n))break;
    }
    if(!atomic_load(&w->quit))atomic_store(&w->failed,true);
    return NULL;
}
struct cw_worker *cw_worker_start(void){
    struct cw_worker *w=calloc(1,sizeof *w);
    if(!w)return NULL;
    atomic_init(&w->quit,false);
    atomic_init(&w->failed,false);
    w->dsp=cw_dsp_create();
    if(!w->dsp || !init_queue(&w->input))goto fail;
    if(!init_queue(&w->output))goto input;
    if(!pthread_create(&w->thread,NULL,process,w))return w;
    destroy_queue(&w->output);
input:
    destroy_queue(&w->input);
fail:
    cw_dsp_destroy(w->dsp);
    free(w);
    return NULL;
}
bool cw_worker_stop(struct cw_worker *w,struct cw_dsp_stats *stats){
    atomic_store(&w->quit,true);
    /* Wake either wait site. wait_slot checks quit before touching a slot. */
    sem_post(&w->input.items);
    sem_post(&w->output.space);
    if(pthread_join(w->thread,NULL))return false;
    bool ok=!atomic_load(&w->failed);
    accumulate(w);
    *stats=w->total;
    destroy_queue(&w->input);
    destroy_queue(&w->output);
    cw_dsp_destroy(w->dsp);
    free(w);
    return ok;
}
