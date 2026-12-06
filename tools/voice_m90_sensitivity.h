#ifndef CUEWIRE_M90_SENSITIVITY_H
#define CUEWIRE_M90_SENSITIVITY_H
#include "voice_m90_calibrate.h"
#define SENS_COUNT 4u
#define SENS_SHIFT 500000000LL
struct sens_rule { unsigned floor, ratio; };
static const struct sens_rule sens_rules[SENS_COUNT]={{64,4},{32,4},{16,4},{32,6}};
struct sens_stat { unsigned eligible,strong,within; int64_t lo,hi; };
struct sens_result { struct sens_stat real[2][SENS_COUNT],control[2][SENS_COUNT]; };
static bool sens_window(const struct calibration *c,int64_t center,
                        int64_t offset,struct sens_stat out[SENS_COUNT])
{
    if(center<CAL_WINDOW || center>INT64_MAX-CAL_WINDOW)return false;
    if(!c->nf || c->features[0].ns>center-CAL_WINDOW ||
       c->features[c->nf-1].ns<center+CAL_WINDOW)return true;
    int64_t mags[2048],peak=0;unsigned count=0;uint32_t best=0;
    for(unsigned j=0;j<c->nf;j++){
        struct cal_feature f=c->features[j];
        if(f.ns<center-CAL_WINDOW)continue;
        if(f.ns>center+CAL_WINDOW)break;
        if(count>=2048)return false;
        mags[count++]=f.mag;
        if(f.mag>best){best=f.mag;peak=f.ns;}
    }
    if(!count)return false;
    qsort(mags,count,sizeof(*mags),cal_cmp_i64);
    int64_t median=mags[(count-1)/2];
    for(unsigned k=0;k<SENS_COUNT;k++){
        struct sens_stat *r=&out[k];r->eligible++;
        if(best<sens_rules[k].floor || best<sens_rules[k].ratio*median)continue;
        int64_t d=center-peak-offset;
        if(!r->strong || d<r->lo)r->lo=d;
        if(!r->strong || d>r->hi)r->hi=d;
        r->strong++;r->within+=d>=-12000000 && d<=12000000;
    }
    return true;
}
static bool sens_compare(const struct calibration *c,const int64_t fixed[2],struct sens_result *out)
{
    if(!fixed || fixed[0]<-CAL_WINDOW || fixed[0]>CAL_WINDOW ||
       fixed[1]<-CAL_WINDOW || fixed[1]>CAL_WINDOW)return false;
    memset(out,0,sizeof(*out));
    for(unsigned i=0;i<c->ne;i++){
        struct cal_event e=c->events[i];
        if((i && e.ns-c->events[i-1].ns<CAL_ISOLATION) ||
           (i+1<c->ne && c->events[i+1].ns-e.ns<CAL_ISOLATION))continue;
        if(!c->nf || c->features[0].ns>e.ns-CAL_WINDOW ||
           c->features[c->nf-1].ns<e.ns+CAL_WINDOW)continue;
        if(!sens_window(c,e.ns,fixed[e.kind],out->real[e.kind]))return false;
        if(e.ns>INT64_MAX-SENS_SHIFT-CAL_WINDOW)continue;
        int64_t t=e.ns+SENS_SHIFT;bool quiet=true;
        for(unsigned j=0;j<c->ne;j++){
            if(llabs(c->events[j].ns-t)<CAL_ISOLATION){quiet=false;break;}
        }
        if(quiet && !sens_window(c,t,fixed[e.kind],out->control[e.kind]))return false;
    }
    return true;
}
#ifdef CUEWIRE_SENS_SELFTEST
#include <assert.h>
#include <stdio.h>
int main(void)
{
    struct calibration *c=calloc(1,sizeof(*c));assert(c);
    uint8_t pcm[64]={0};assert(cal_pcm(c,1000000000,0,pcm,32));
    memset(c,0,sizeof(*c));
    for(unsigned i=0;i<10000;i++)c->features[c->nf++]=(struct cal_feature){1000000000LL+i*1000000LL,4};
    const int64_t offsets[2]={-10000000,20000000};
    for(unsigned i=0;i<8;i++){
        unsigned pos=500+i*1000,k=i%2;
        assert(cal_event_add(c,c->features[pos].ns,k));
        unsigned peak=(unsigned)((int)pos-(int)(offsets[k]/1000000));
        c->features[peak].mag=(i<2?100:i<4?40:i<6?20:8);
        if(i==0)c->features[pos+510].mag=40; /* deliberate control hit */
    }
    struct sens_result s;struct cal_result ref[2];
    assert(sens_compare(c,offsets,&s));assert(cal_validate(c,ref,offsets));
    for(unsigned k=0;k<2;k++){
        assert(s.real[k][0].eligible==4 && s.real[k][0].strong==1);
        assert(s.real[k][0].strong==ref[k].holdout && s.real[k][0].within==ref[k].within_12ms);
        assert(s.real[k][1].strong==2 && s.real[k][2].strong==3 && s.real[k][3].strong==2);
        assert(s.real[k][2].within==3 && s.real[k][2].lo==0 && s.real[k][2].hi==0);
        assert(s.control[k][0].eligible==4 && s.control[k][0].strong==0);
    }
    assert(s.control[0][1].within==1 && s.control[1][1].within==0);
    assert(!sens_compare(c,NULL,&s));
    free(c);puts("M9.0f sensitivity selftest: OK");return 0;
}
#endif
#endif
