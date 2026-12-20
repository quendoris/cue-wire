/* Native implementation of the M9.2 AcousticE strong live path.
 * All mutable storage belongs to the processing thread. No allocations,
 * locks, files or device calls in the signal processing functions. */
#include "cuewire_dsp.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

enum { RING=8192, FRAME=240, SHORT=48, HOP=128, NFFT=1024, BINS=513,
       HPSS=0, ATTACK=1, TAIL=2, HISTORY=93, BASE=62, LAG=1440, SAFE=32112 };
static const double tau=6.283185307179586476925286766559;
/* scipy.signal.butter(4, band, btype='bandpass', fs=48000, output='sos')
 * b0,b1,b2,a1,a2 with a0=1. Bands (1300,9000) and (90,470) Hz. */
static const double coeff[2][4][5]={
    {{.023062627688301324,.04612525537660265,.023062627688301324,-.6641912061100091,.1769410446530017},
     {1,2,1,-.6318900486514993,.5673864756002137},
     {1,-2,1,-1.6546496925972216,.6936976827809073},
     {1,-2,1,-1.871778757806872,.9005818845242504}},
    {{3.588381128642789e-07,7.176762257285578e-07,3.588381128642789e-07,-1.9325787988296954,.9345372846322574},
     {1,2,1,-1.9653385430625907,.9688556558082159},
     {1,-2,1,-1.975800848261268,.9760572184211196},
     {1,-2,1,-1.993453990913628,.9936005190517032}}
};
struct complex_pair {double r,i;};
struct analysis {
    uint64_t tag;
    float re[BINS],im[BINS],mag[BINS],perc[BINS];
};
struct synthesis {uint64_t tag;float data[NFFT];};
struct cw_dsp {
    struct complex_pair roots[NFFT/2];
    float win[NFFT];
    double hann[100],band[3][BINS];
    /* All fields below stats are per-epoch state. */
    struct cw_dsp_stats stats;
    int16_t raw[RING];
    double mask[RING],zi[2][4][2],energy[HISTORY],pitch_input[100];
    double gain[64],pitch[64];
    unsigned negatives,broad_run;
    uint64_t pitch_hold,broad_hold;
    struct analysis analysis[2][32];
    struct synthesis synth[3][16];
    struct complex_pair fft[NFFT];
};
static double clip01(double v){return v<0?0:v>1?1:v;}
static unsigned size_of(int kind){return kind==ATTACK?512:1024;}
static int bounded(int x){return x>SAFE?SAFE:x< -SAFE?-SAFE:x;}
static double sample(const struct cw_dsp *s,uint64_t t){
    return bounded(s->raw[t%RING])/32768.;
}
struct cw_dsp *cw_dsp_create(void){
    struct cw_dsp *s=calloc(1,sizeof *s);
    if(!s)return NULL;
    for(int j=0;j<NFFT;j++){
        double a=tau*j/NFFT;
        s->win[j]=(float)(.5-.5*cos(a));
        if(j<NFFT/2)s->roots[j]=(struct complex_pair){cos(a),-sin(a)};
    }
    for(int j=0;j<100;j++)s->hann[j]=.5-.5*cos(tau*j/99);
    const int low[]={650,1000,900},width[]={800,1000,950},high[]={13500,14000,13000};
    for(int k=0;k<3;k++)for(unsigned j=0;j<=size_of(k)/2;j++){
        double f=48000.*j/size_of(k),v=clip01((f-low[k])/width[k]);
        s->band[k][j]=v*v*clip01((high[k]-f)/2000.);
    }
    return s;
}
void cw_dsp_reset(struct cw_dsp *s){
    memset((char *)s+offsetof(struct cw_dsp,stats),0,sizeof *s - offsetof(struct cw_dsp,stats));
}
void cw_dsp_destroy(struct cw_dsp *s){free(s);}
struct cw_dsp_stats cw_dsp_stats(const struct cw_dsp *s){return s->stats;}

static double filter(struct cw_dsp *s,int band,double x){
    for(int j=0;j<4;j++){
        double *z=s->zi[band][j];
        const double *c=coeff[band][j];
        double y=c[0]*x+z[0];
        z[0]=c[1]*x-c[3]*y+z[1];
        z[1]=c[2]*x-c[4]*y;
        x=y;
    }
    return x;
}
static void transient(struct cw_dsp *s,uint64_t t,double rms){
    uint64_t row=t/SHORT;
    if(row>=HISTORY){
        double v[BASE];
        for(int i=0;i<BASE;i++){
            double val=s->energy[(row+i)%HISTORY];
            int j=i;
            while(j && v[j-1]>val){v[j]=v[j-1];j--;}
            v[j]=val;
        }
        bool positive=rms>=fmax(.0005,2*(v[30]+v[31]));
        if(positive && s->negatives==2){
            s->stats.onsets++;
            /* Evidence before the first complete history is unknown.
             * The mask has a 144-sample attack and 384-sample release. */
            for(int j=-144;j<1680;j++){
                uint64_t a=t+j;
                if(a<HISTORY*SHORT)continue;
                double m=.5*clip01(fmin((j+144)/144.,(1679-j)/384.));
                if(m>s->mask[a%RING])s->mask[a%RING]=m;
            }
        }
        if(positive)s->negatives=0;
        else if(s->negatives<2)s->negatives++;
    }
    s->energy[row%HISTORY]=rms;
}
static double pitch_at(struct cw_dsp *s,uint64_t end){
    if(end<2400)return 0;
    double mean=0,w[100],energy=0,best=-2;
    int lag=7;
    for(int i=0;i<100;i++)mean+=s->pitch_input[i];
    for(int i=0;i<100;i++){
        w[i]=(s->pitch_input[i]-mean/100)*s->hann[i];
        energy+=w[i]*w[i];
    }
    if(energy<=.0001)return 0;
    for(int k=7;k<=22;k++){
        double ab=0,aa=0,bb=0;
        for(int j=k;j<100;j++){
            double a=w[j-k],b=w[j];
            ab+=a*b;aa+=a*a;bb+=b*b;
        }
        double score=ab/sqrt(aa*bb+1e-24);
        if(score>best){best=score;lag=k;}
    }
    if(best<=.66)return 0;
    s->pitch_hold=end+5760;
    return 2000./lag;
}
static void evidence(struct cw_dsp *s,uint64_t end){
    uint64_t start=end-FRAME;
    double prev=start?sample(s,start-1):0,sum=0,peak=0,high=0;
    unsigned count=0;
    memmove(s->pitch_input,s->pitch_input+10,90*sizeof(double));
    for(unsigned i=0;i<FRAME;i++){
        double x=sample(s,start+i),d=fabs(x-prev);
        prev=x;sum+=d*d;
        if(d>peak)peak=d;
        if(d>=.005)count++;
        double y=filter(s,0,x),low=filter(s,1,x);
        high+=y*y;
        if(i%24==23)s->pitch_input[90+i/24]=low;
        if(i%SHORT==SHORT-1){
            transient(s,start+i+1-SHORT,sqrt(high/SHORT));
            high=0;
        }
    }
    double rms=sqrt(sum/FRAME);
    bool broad=rms>=.003 && peak<=6*rms && count>=60;
    if(!broad)s->broad_run=0;
    else if(s->broad_run<4)s->broad_run++;
    if(s->broad_run==4)s->broad_hold=end+3840;
    unsigned slot=(end/FRAME)%64;
    s->pitch[slot]=pitch_at(s,end);
    s->gain[slot]=(end<2400 || broad || end<s->broad_hold)?0:end<s->pitch_hold?.25:.5;
}
static double weight(struct cw_dsp *s,uint64_t a){
    unsigned slot=(a/FRAME)%64;
    double u=(a%FRAME)/239.,p=s->gain[slot],c=s->gain[(slot+1)%64],n=s->gain[(slot+2)%64];
    double m=s->mask[a%RING];
    s->mask[a%RING]=0;
    return m*fmax(0,fmin(c,fmin(p+(c-p)*u,n+(c-n)*(1-u))));
}

/* In-place radix-2 transforms. Double butterfly arithmetic, float32
 * analysis and overlap-add storage, matching the reference stage boundaries. */
static void transform(struct cw_dsp *s,unsigned n,bool inverse){
    struct complex_pair *z=s->fft;
    for(unsigned i=1,j=0;i<n;i++){
        unsigned bit=n>>1;
        while(j&bit){j^=bit;bit>>=1;}
        j^=bit;
        if(i<j){struct complex_pair tmp=z[i];z[i]=z[j];z[j]=tmp;}
    }
    for(unsigned step=2;step<=n;step*=2){
        unsigned half=step/2;
        for(unsigned i=0;i<n;i+=step)for(unsigned j=0;j<half;j++){
            struct complex_pair w=s->roots[j*(NFFT/step)],a=z[i+j],b=z[i+j+half];
            if(inverse)w.i=-w.i;
            double re=b.r*w.r-b.i*w.i,im=b.r*w.i+b.i*w.r;
            z[i+j]=(struct complex_pair){a.r+re,a.i+im};
            z[i+j+half]=(struct complex_pair){a.r-re,a.i-im};
        }
    }
}
static float median(float *v,int n){
    for(int i=1;i<n;i++){
        int j=i;
        float x=v[i];
        while(j && v[j-1]>x){v[j]=v[j-1];j--;}
        v[j]=x;
    }
    return v[n/2];
}
static struct analysis *analyze(struct cw_dsp *s,unsigned n,uint64_t j){
    struct analysis *a=&s->analysis[n==512][j%32];
    if(a->tag==j+1)return a;
    const unsigned stride=NFFT/n;
    for(unsigned i=0;i<n;i++){
        uint64_t t=j*HOP+i;
        double v=t<n/2?0:sample(s,t-n/2);
        s->fft[i]=(struct complex_pair){v*s->win[i*stride],0};
    }
    transform(s,n,false);
    int bins=(int)n/2+1,rad=n==512?9:5;
    for(int i=0;i<bins;i++){
        a->re[i]=(float)(s->fft[i].r*2/n);
        a->im[i]=(float)(s->fft[i].i*2/n);
        a->mag[i]=hypotf(a->re[i],a->im[i]);
    }
    for(int i=0;i<bins;i++){
        float slice[19];
        for(int k=-rad;k<=rad;k++){
            int p=i+k;
            if(p<0)p=-1-p;
            if(p>=bins)p=2*bins-1-p;
            slice[k+rad]=a->mag[p];
        }
        a->perc[i]=median(slice,2*rad+1);
    }
    a->tag=j+1;
    return a;
}
static const float *synthesize(struct cw_dsp *s,int kind,uint64_t j){
    struct synthesis *y=&s->synth[kind][j%16];
    if(y->tag==j+1)return y->data;
    unsigned n=size_of(kind);
    int rad=kind==TAIL?4:3;
    const struct analysis *rows[9];
    for(int k=-rad;k<=rad;k++){
        int64_t t=(int64_t)j+k;
        rows[k+rad]=analyze(s,n,(uint64_t)(t<0?-1-t:t));
    }
    const struct analysis *cur=rows[rad];
    double pitch=s->pitch[j*HOP/FRAME%64];
    for(unsigned bin=0;bin<=n/2;bin++){
        float v[9];
        for(int k=0;k<=2*rad;k++)v[k]=rows[k]->mag[bin];
        float h=median(v,2*rad+1),p=cur->perc[bin];
        float ratio=p*p/(p*p+h*h+1e-13f);
        double soft=ratio*s->band[kind][bin];
        if(kind==TAIL){
            double f=48000.*bin/n,safe=f<4200?0.:1.;
            if(pitch>0){
                double d=(f-nearbyint(f/pitch)*pitch)/35.;
                safe=1.-exp(-.5*d*d);
            }
            soft=(.35f+.30f*ratio)*safe*s->band[kind][bin];
        }
        float g=(float)soft,re=cur->re[bin]*g,im=cur->im[bin]*g;
        s->fft[bin]=(struct complex_pair){re,im};
        if(bin && bin<n/2)s->fft[n-bin]=(struct complex_pair){re,-im};
    }
    transform(s,n,true);
    for(unsigned k=0;k<n;k++)y->data[k]=(float)(s->fft[k].r*.5)*s->win[k*(NFFT/n)];
    y->tag=j+1;
    return y->data;
}
static void overlap(struct cw_dsp *s,int kind,uint64_t a,float *out){
    unsigned n=size_of(kind);
    float norm[CW_TILE]={0};
    uint64_t first=a<n/2?0:(a-n/2)/HOP+1;
    uint64_t last=(a+CW_TILE-1+n/2)/HOP;
    for(uint64_t j=first;j<=last;j++){
        const float *r=synthesize(s,kind,j);
        for(unsigned i=0;i<CW_TILE;i++){
            uint64_t t=a+i+n/2-j*HOP;
            if(t>=n)continue;
            float w=s->win[t*(NFFT/n)];
            out[i]+=r[t];
            norm[i]+=w*w;
        }
    }
    for(unsigned i=0;i<CW_TILE;i++)if(norm[i]>1e-10f)out[i]/=norm[i];
}
static int16_t subtract_checked(int16_t x,double removal){
    double y=nearbyint(x-32768.*removal);
    return (y>=-32768 && y<=32767)?(int16_t)y:x;
}
static void render_tile(struct cw_dsp *s,int16_t *pcm){
    uint64_t a=s->stats.emitted;
    double w[CW_TILE];
    unsigned active=0;
    for(unsigned i=0;i<CW_TILE;i++){
        pcm[i]=s->raw[(a+i)%RING];
        w[i]=weight(s,a+i);
        if(w[i]>0)active++;
    }
    if(!active)return;
    s->stats.active_tiles++;
    s->stats.weighted+=active;
    float ref[3][CW_TILE]={{0}};
    for(int k=0;k<3;k++)overlap(s,k,a,ref[k]);
    for(unsigned i=0;i<CW_TILE;i++){
        if(!w[i] || abs(pcm[i])>SAFE)continue;
        int16_t base=subtract_checked(pcm[i],w[i]*ref[HPSS][i]);
        int16_t y=abs(base)>SAFE?base:subtract_checked(base,w[i]*(1.125*ref[ATTACK][i]+.75*ref[TAIL][i]));
        if(y!=pcm[i])s->stats.changed++;
        pcm[i]=y;
    }
}
bool cw_dsp_feed(struct cw_dsp *s,const int16_t *pcm,size_t count,cw_emit emit,void *opaque){
    if(!s || !pcm || !count || count>512 || !emit || s->stats.received>INT64_MAX-4096)return false;
    for(size_t i=0;i<count;i++){
        if(abs(pcm[i])>SAFE)s->stats.peaks++;
        s->raw[s->stats.received%RING]=pcm[i];
        uint64_t end=++s->stats.received;
        if(end%FRAME)continue;
        evidence(s,end);
        /* 1152 sample mask lookahead rounded to the 240 grid, then one
         * future gain row. Covers the 1408 sample spectral lookahead. */
        while(s->stats.emitted+CW_TILE+LAG<=end){
            int16_t y[CW_TILE];
            render_tile(s,y);
            if(!emit(opaque,s->stats.emitted,y,CW_TILE))return false;
            s->stats.emitted+=CW_TILE;
        }
    }
    return true;
}
