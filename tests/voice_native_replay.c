#include "../tools/cuewire_dsp.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

static bool publish(void *opaque,uint64_t a,const int16_t *pcm,size_t n){
    uint64_t *pos=opaque;
    if(*pos!=a || n!=CW_TILE || fwrite(pcm,sizeof *pcm,n,stdout)!=n)return false;
    *pos+=n;
    return true;
}
int main(int argc,char **argv){
    int chunk=argc==2?atoi(argv[1]):0;
    if(chunk<1 || chunk>512)return 2;
    struct cw_dsp *s=cw_dsp_create();
    if(!s)return 1;
    uint64_t pos=0;
    int16_t pcm[512];
    size_t n;
    while((n=fread(pcm,sizeof *pcm,chunk,stdin)))
        if(!cw_dsp_feed(s,pcm,n,publish,&pos))return 1;
    struct cw_dsp_stats z=cw_dsp_stats(s);
    cw_dsp_destroy(s);
    fprintf(stderr,"%" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
            z.onsets,z.active_tiles,z.weighted,z.changed);
    return ferror(stdin) || fflush(stdout) || pos!=z.emitted;
}
