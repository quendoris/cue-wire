#ifndef CUEWIRE_M90_INGEST_H
#define CUEWIRE_M90_INGEST_H
#include <stdint.h>
#include <stdbool.h>
#include <limits.h>
#include <stddef.h>
#include <string.h>

#define INGEST_BLOCK 512u
#define INGEST_MAX_FRAMES 8192u
struct ingest_range { uint64_t count; int64_t min,max; };
struct ingest_point { uint64_t sample,tick; int64_t ns; };
struct ingest_stats {
    uint64_t frames, blocks, short_blocks, outside_range, rail_samples;
    uint64_t rejected, epochs, clock_breaks, clock_pairs, residual_overflows;
    uint32_t peak_abs;
    struct ingest_point first, last, history[4];
    unsigned history_count, history_next;
    bool clock_valid;
    struct ingest_range epoch_residual, local_residual[4];
};
static void ingest_add(struct ingest_stats *s,struct ingest_range *r,__int128 v)
{
    if(v<INT64_MIN || v>INT64_MAX){s->residual_overflows++;return;}
    int64_t x=(int64_t)v;
    if(!r->count || x<r->min)r->min=x;
    if(!r->count || x>r->max)r->max=x;
    r->count++;
}
static void ingest_break(struct ingest_stats *s)
{
    if(s->clock_valid)s->clock_breaks++;
    s->clock_valid=false;s->history_count=s->history_next=0;
}
static void ingest_residual(struct ingest_stats *s,struct ingest_range *r,
                            struct ingest_point a,struct ingest_point b)
{
    ingest_add(s,r,((__int128)b.ns-a.ns)*48000-((__int128)b.sample-a.sample)*1000000000);
}
static void ingest_clock(struct ingest_stats *s,uint64_t sample,uint64_t tick,
                         int64_t ns,bool valid)
{
    if(!valid || ns<=0){ingest_break(s);return;}
    struct ingest_point p={sample,tick,ns};
    if(s->clock_valid && (sample<=s->last.sample || tick<=s->last.tick ||
        ns<=s->last.ns || tick-s->last.tick!=sample-s->last.sample))ingest_break(s);
    if(!s->clock_valid){s->first=p;s->epochs++;s->clock_valid=true;}
    else {
        s->clock_pairs++;
        ingest_residual(s,&s->epoch_residual,s->first,p);
        for(unsigned k=1;k<=s->history_count;k++)
            ingest_residual(s,&s->local_residual[k-1],s->history[(s->history_next+4-k)%4],p);
    }
    s->history[s->history_next]=p;s->history_next=(s->history_next+1)%4;
    if(s->history_count<4)s->history_count++;
    s->last=p;
}
/* Callback sees one contiguous ephemeral byte block, in absolute PCM order. */
typedef void (*ingest_sink)(void *,uint64_t,const uint8_t *,uint32_t);
static bool ingest_pcm(struct ingest_stats *s,const uint8_t *data,uint32_t maxsize,
                       uint32_t offset,uint32_t size,ingest_sink sink,void *ctx)
{
    if(!data || !maxsize || maxsize%2 || offset%2 || !size || size%2 ||
       size>maxsize || size/2>INGEST_MAX_FRAMES || !sink || UINT64_MAX-s->frames<size/2){
        s->rejected++;return false;
    }
    uint32_t pos=offset%maxsize,remaining=size/2;
    while(remaining){
        uint8_t block[2*INGEST_BLOCK];
        uint32_t n=remaining<INGEST_BLOCK?remaining:INGEST_BLOCK;
        uint32_t bytes=2*n,first=maxsize-pos;
        if(first>bytes)first=bytes;
        memcpy(block,data+pos,first);
        if(first<bytes)memcpy(block+first,data,bytes-first);
        for(uint32_t j=0;j<n;j++){
            uint32_t u=(uint32_t)block[2*j]+256u*block[2*j+1];
            uint32_t mag=u<32768u?u:65536u-u;
            if(mag>s->peak_abs)s->peak_abs=mag;
            s->outside_range+=mag>=32113u;
            s->rail_samples+=u==32767u || u==32768u;
        }
        sink(ctx,s->frames,block,n);
        s->frames+=n;s->blocks++;s->short_blocks+=n<INGEST_BLOCK;
        remaining-=n;pos=(uint32_t)(((uint64_t)pos+bytes)%maxsize);
    }
    return true;
}
#ifdef CUEWIRE_INGEST_SELFTEST
#include <assert.h>
#include <stdio.h>
struct verify { const uint8_t *data; uint32_t cap,pos; uint64_t frames; };
static void check_block(void *ctx,uint64_t a,const uint8_t *b,uint32_t n)
{
    struct verify *v=ctx;assert(a==v->frames && n && n<=INGEST_BLOCK);
    for(uint32_t j=0;j<2*n;j++)assert(b[j]==v->data[(v->pos+j)%v->cap]);
    v->pos=(v->pos+2*n)%v->cap;v->frames+=n;
}
int main(void)
{
    uint8_t data[2050];
    for(unsigned j=0;j<sizeof(data);j++)data[j]=(uint8_t)(j*71u+13u);
    for(unsigned offset=0;offset<sizeof(data);offset+=2){
        for(unsigned frames=1;frames<=1025;frames+=64){
            struct ingest_stats s={0};struct verify v={data,sizeof(data),offset,0};
            assert(ingest_pcm(&s,data,sizeof(data),offset+sizeof(data),2*frames,check_block,&v));
            assert(s.frames==frames && v.frames==frames && s.blocks==(frames+511)/512);
            assert(s.short_blocks==(frames%512!=0));
        }
    }
    struct ingest_stats s={0};uint8_t rails[]={0xff,0x7f,0x00,0x80,0x70,0x7d,0x71,0x7d,0,0};
    struct verify v={rails,sizeof(rails),0,0};
    assert(ingest_pcm(&s,rails,sizeof(rails),0,sizeof(rails),check_block,&v));
    assert(s.peak_abs==32768 && s.rail_samples==2 && s.outside_range==3);
    assert(!ingest_pcm(&s,rails,sizeof(rails),1,2,check_block,&v));
    assert(!ingest_pcm(&s,rails,sizeof(rails),0,11,check_block,&v));
    assert(s.rejected==2 && s.frames==5);
    for(unsigned j=0;j<10;j++)ingest_clock(&s,j*480,100+j*480,1000000000+j*10000000,true);
    assert(s.epochs==1 && s.clock_pairs==9 && s.epoch_residual.max==0);
    for(unsigned k=0;k<4;k++)assert(s.local_residual[k].count==9-k && s.local_residual[k].min==0);
    ingest_clock(&s,4800,4900,1100000001,true);
    assert(s.epoch_residual.max==48000 && s.local_residual[3].max==48000);
    ingest_clock(&s,5280,5381,1110000000,true);
    assert(s.epochs==2 && s.clock_breaks==1 && s.clock_pairs==10);
    ingest_clock(&s,5760,5861,1120000000,false);
    assert(!s.clock_valid && s.clock_breaks==2);
    puts("M9.0c ingest selftest: OK (17425 wrapped/linear chunks)");
    return 0;
}
#endif
#endif
