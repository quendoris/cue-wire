#ifndef CUEWIRE_M90_CALIBRATE_H
#define CUEWIRE_M90_CALIBRATE_H
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#define CAL_FEATURE_CAP 131072u
#define CAL_EVENT_CAP 512u
#define CAL_TILE 32u
#define CAL_WINDOW 120000000LL
#define CAL_ISOLATION 300000000LL
struct cal_feature { int64_t ns; uint32_t mag; };
struct cal_event { int64_t ns; unsigned kind; };
struct calibration {
    struct cal_feature features[CAL_FEATURE_CAP];
    struct cal_event events[CAL_EVENT_CAP];
    unsigned nf,ne;
    int32_t previous;
    bool have_previous;
};
struct cal_result {
    unsigned isolated, edge, crowded, weak, train, holdout, within_12ms;
    int64_t offset, residual_min, residual_max;
};
static bool cal_event_add(struct calibration *c,int64_t ns,unsigned kind)
{
    if(ns<CAL_WINDOW || ns>INT64_MAX-CAL_WINDOW || kind>1 || c->ne>=CAL_EVENT_CAP ||
       (c->ne && ns<c->events[c->ne-1].ns))return false;
    c->events[c->ne++]=(struct cal_event){ns,kind};return true;
}
/* Graph-cycle label plus nominal intra-buffer displacement. Not ADC time. */
static bool cal_pcm(struct calibration *c,int64_t cycle_ns,uint64_t offset,
                    const uint8_t *pcm,uint32_t n)
{
    if(!pcm || !n || n>512 || offset>8192 || cycle_ns<0 ||
       cycle_ns>INT64_MAX-200000000LL)return false;
    for(uint32_t a=0;a<n;a+=CAL_TILE){
        uint32_t end=n-a<CAL_TILE?n:a+CAL_TILE,peak=a,mag=0;
        if(c->nf>=CAL_FEATURE_CAP)return false;
        for(uint32_t j=a;j<end;j++){
            uint32_t u=(uint32_t)pcm[2*j]+256u*pcm[2*j+1];
            int32_t x=u<32768u?(int32_t)u:(int32_t)u-65536;
            uint32_t d=c->have_previous?(uint32_t)abs(x-c->previous):0;
            c->previous=x;c->have_previous=true;
            if(d>mag){mag=d;peak=j;}
        }
        int64_t t=cycle_ns+(int64_t)((offset+peak)*1000000000ULL/48000);
        if(c->nf && t<=c->features[c->nf-1].ns)return false;
        c->features[c->nf++]=(struct cal_feature){t,mag};
    }
    return true;
}
static int cal_cmp_i64(const void *a,const void *b)
{
    int64_t x=*(const int64_t *)a,y=*(const int64_t *)b;
    return (x>y)-(x<y);
}
static bool cal_summarize_mode(const struct calibration *c,struct cal_result out[2],
                               const int64_t fixed[2])
{
    if(fixed && (fixed[0]<-CAL_WINDOW || fixed[0]>CAL_WINDOW ||
                 fixed[1]<-CAL_WINDOW || fixed[1]>CAL_WINDOW))return false;
    int64_t train[2][CAL_EVENT_CAP],test[2][CAL_EVENT_CAP];
    unsigned seen[2]={0,0};
    memset(out,0,2*sizeof(*out));
    for(unsigned i=0;i<c->ne;i++){
        struct cal_event e=c->events[i];struct cal_result *r=&out[e.kind];
        if((i && e.ns-c->events[i-1].ns<CAL_ISOLATION) ||
           (i+1<c->ne && c->events[i+1].ns-e.ns<CAL_ISOLATION)){
            r->crowded++;continue;
        }
        if(!c->nf || c->features[0].ns>e.ns-CAL_WINDOW ||
           c->features[c->nf-1].ns<e.ns+CAL_WINDOW){r->edge++;continue;}
        r->isolated++;
        /* Split before scoring, by isolated-event ordinal within class. */
        bool held=fixed || (seen[e.kind]++%2)!=0;
        int64_t mags[2048];unsigned count=0;uint32_t best=0;int64_t peak=0;
        for(unsigned j=0;j<c->nf;j++){
            struct cal_feature f=c->features[j];
            if(f.ns<e.ns-CAL_WINDOW)continue;
            if(f.ns>e.ns+CAL_WINDOW)break;
            if(count>=2048)return false;
            mags[count++]=f.mag;
            if(f.mag>best){best=f.mag;peak=f.ns;}
        }
        if(!count){r->weak++;continue;}
        qsort(mags,count,sizeof(*mags),cal_cmp_i64);
        if(best<64 || best<4*mags[(count-1)/2]){r->weak++;continue;}
        int64_t lag=e.ns-peak; /* subtract offset to align event to feature */
        if(held)test[e.kind][r->holdout++]=lag;
        else train[e.kind][r->train++]=lag;
    }
    for(unsigned k=0;k<2;k++){
        struct cal_result *r=&out[k];
        if(fixed)r->offset=fixed[k];
        else {
            if(!r->train)continue;
            qsort(train[k],r->train,sizeof(int64_t),cal_cmp_i64);
            r->offset=train[k][(r->train-1)/2];
        }
        for(unsigned i=0;i<r->holdout;i++){
            int64_t d=test[k][i]-r->offset;
            if(!i || d<r->residual_min)r->residual_min=d;
            if(!i || d>r->residual_max)r->residual_max=d;
            r->within_12ms+=d>=-12000000 && d<=12000000;
        }
    }
    return true;
}
static inline bool cal_summarize(const struct calibration *c,struct cal_result out[2])
{
    return cal_summarize_mode(c,out,NULL);
}
static inline bool cal_validate(const struct calibration *c,struct cal_result out[2],
                                const int64_t fixed[2])
{
    return fixed && cal_summarize_mode(c,out,fixed);
}
#ifdef CUEWIRE_CAL_SELFTEST
#include <assert.h>
#include <stdio.h>
int main(void)
{
    struct calibration *c=calloc(1,sizeof(*c));assert(c);
    uint8_t pcm[64]={0};pcm[14]=0x00;pcm[15]=0x80;
    assert(cal_pcm(c,1000000000,0,pcm,32));
    assert(c->nf==1 && c->features[0].mag==32768 && c->features[0].ns==1000145833);
    assert(!cal_pcm(c,1000000000,0,pcm,32));
    memset(c,0,sizeof(*c));
    for(unsigned i=0;i<9000;i++)c->features[c->nf++]=(struct cal_feature){1000000000LL+i*1000000LL,1};
    for(unsigned i=0;i<12;i++){
        unsigned pos=500+i*600;
        unsigned kind=i%2;
        int64_t lag=kind?20000000:-10000000;
        if(i%4>=2)lag+=3000000;
        c->features[pos].mag=1000;
        assert(cal_event_add(c,c->features[pos].ns+lag,kind));
    }
    struct cal_result r[2];assert(cal_summarize(c,r));
    for(unsigned k=0;k<2;k++){
        assert(r[k].isolated==6 && r[k].train==3 && r[k].holdout==3);
        assert(r[k].offset==(k?20000000:-10000000));
        assert(r[k].residual_min==3000000 && r[k].residual_max==3000000 && r[k].within_12ms==3);
    }
    const int64_t fixed[2]={-10000000,20000000};
    assert(cal_validate(c,r,fixed));
    for(unsigned k=0;k<2;k++){
        assert(r[k].isolated==6 && r[k].train==0 && r[k].holdout==6);
        assert(r[k].offset==fixed[k] && r[k].residual_min==0 &&
               r[k].residual_max==3000000 && r[k].within_12ms==6);
    }
    const int64_t wrong[2]={10000000,40000000};
    assert(cal_validate(c,r,wrong));
    for(unsigned k=0;k<2;k++){
        assert(r[k].train==0 && r[k].holdout==6 && r[k].offset==wrong[k]);
        assert(r[k].residual_min==-20000000 && r[k].residual_max==-17000000 && r[k].within_12ms==0);
    }
    const int64_t invalid[2]={INT64_MAX,0};
    assert(!cal_validate(c,r,invalid) && !cal_validate(c,r,NULL));
    assert(!cal_event_add(c,1000000000,0));
    assert(cal_event_add(c,9500000000,0));assert(cal_event_add(c,9600000000,1));
    assert(cal_summarize(c,r));assert(r[0].crowded==1 && r[1].crowded==1);
    memset(c,0,sizeof(*c));assert(cal_event_add(c,1000000000,0));assert(cal_summarize(c,r));assert(r[0].edge==1);
    free(c);puts("M9.0d/e calibration arithmetic selftest: OK");return 0;
}
#endif
#endif
