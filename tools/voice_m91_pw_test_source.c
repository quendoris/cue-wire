/* M9.1b: finite temporary PipeWire Audio/Source, synthetic PCM only. */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <inttypes.h>
#define PERIOD 1021u
#define MAX_FRAMES 8192u
static void fill_pattern(uint8_t *dst,uint64_t start,uint32_t n)
{
    for(uint32_t i=0;i<n;i++){
        uint16_t u=(uint16_t)((int32_t)((start%PERIOD+i)%PERIOD)-510);
        dst[2*i]=(uint8_t)u;dst[2*i+1]=(uint8_t)(u>>8);
    }
}
#ifdef CUEWIRE_SOURCE_SELFTEST
#include <assert.h>
#include <string.h>
int main(void)
{
    uint8_t whole[2*4097],split[2*4097];
    fill_pattern(whole,1019,4097);
    for(uint32_t a=0;a<4097;a+=137){
        uint32_t n=4097-a<137?4097-a:137;
        fill_pattern(split+2*a,1019+a,n);
    }
    assert(!memcmp(whole,split,sizeof(whole)));
    for(uint32_t i=0;i<4097;i++){
        uint16_t u=(uint16_t)(whole[2*i]+256u*whole[2*i+1]);
        assert(u==(uint16_t)((int32_t)((1019+i)%PERIOD)-510));
    }
    puts("M9.1b source pattern selftest: OK");
    return 0;
}
#else
#include <signal.h>
#include <unistd.h>
#include <time.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
struct source {
    struct pw_main_loop *loop;
    struct pw_stream *stream;
    bool stopping,failed,format_ok,registered,streaming,timed_out,interrupted;
    uint64_t frames,buffers,no_buffer,short_request,zero_requested;
    uint32_t min_frames,max_frames;
};
static void stop(struct source *s,bool failed)
{
    s->failed|=failed;s->stopping=true;pw_main_loop_quit(s->loop);
}
static void state(void *data,enum pw_stream_state old,enum pw_stream_state now,const char *error)
{
    struct source *s=data;(void)old;
    if(s->stopping)return;
    if(now==PW_STREAM_STATE_PAUSED || now==PW_STREAM_STATE_STREAMING){
        if(!s->registered){
            s->registered=true;
            fprintf(stderr,"CueWire TEST source registered (synthetic only)\n");
        }
        if(now==PW_STREAM_STATE_STREAMING)s->streaming=true;
    }
    if(now==PW_STREAM_STATE_ERROR || (s->registered && now==PW_STREAM_STATE_UNCONNECTED)){
        fprintf(stderr,"source stopped: %s\n",error?error:"disconnected");stop(s,true);
    }
}
static void format(void *data,uint32_t id,const struct spa_pod *param)
{
    struct source *s=data;
    if(id!=SPA_PARAM_Format || s->stopping)return;
    if(!param){s->format_ok=false;return;}
    struct spa_audio_info_raw info={0};
    if(spa_format_audio_raw_parse(param,&info)<0 ||
       info.format!=SPA_AUDIO_FORMAT_S16_LE || info.rate!=48000 || info.channels!=1){
        stop(s,true);return;
    }
    s->format_ok=true;
}
static void process(void *data)
{
    struct source *s=data;
    if(s->stopping)return;
    struct pw_buffer *b=pw_stream_dequeue_buffer(s->stream);
    if(!b){s->no_buffer++;stop(s,true);return;}
    struct spa_buffer *buf=b->buffer;
    if(!s->format_ok || !buf || buf->n_datas!=1 || !buf->datas[0].data ||
       !buf->datas[0].chunk || buf->datas[0].maxsize<2){stop(s,true);return;}
    struct spa_data *d=&buf->datas[0];
    uint64_t cap=d->maxsize/2;
    if(cap>MAX_FRAMES)cap=MAX_FRAMES;
    uint64_t n=b->requested;
    if(!n){s->zero_requested++;n=cap<1024?cap:1024;}
    if(n>cap){s->short_request++;n=cap;}
    if(!n || UINT64_MAX-s->frames<n){stop(s,true);return;}
    fill_pattern(d->data,s->frames,(uint32_t)n);
    d->chunk->offset=0;d->chunk->stride=2;d->chunk->size=(uint32_t)(2*n);
    d->chunk->flags=0;b->size=n;
    if(pw_stream_queue_buffer(s->stream,b)<0){stop(s,true);return;}
    if(!s->buffers || n<s->min_frames)s->min_frames=(uint32_t)n;
    if(!s->buffers || n>s->max_frames)s->max_frames=(uint32_t)n;
    s->frames+=n;s->buffers++;
}
static void on_signal(void *data,int sig)
{
    struct source *s=data;(void)sig;s->interrupted=true;stop(s,false);
}
static void on_timer(void *data,uint64_t n)
{
    struct source *s=data;(void)n;s->timed_out=true;stop(s,false);
}
static const struct pw_stream_events events={
    PW_VERSION_STREAM_EVENTS,.state_changed=state,.param_changed=format,.process=process
};
int main(int argc,char **argv)
{
    if(argc!=2){fprintf(stderr,"usage: %s seconds(10..120)\n",argv[0]);return 2;}
    char *end=NULL;long seconds=strtol(argv[1],&end,10);
    if(*end || seconds<10 || seconds>120)return 2;
    alarm((unsigned)seconds+5);
    pw_init(NULL,NULL);
    struct source s={0};
    s.loop=pw_main_loop_new(NULL);
    if(!s.loop){pw_deinit();return 2;}
    struct pw_loop *loop=pw_main_loop_get_loop(s.loop);
    struct spa_source *timer=pw_loop_add_timer(loop,on_timer,&s);
    struct timespec duration={.tv_sec=seconds};
    if(!timer || !pw_loop_add_signal(loop,SIGINT,on_signal,&s) ||
       !pw_loop_add_signal(loop,SIGTERM,on_signal,&s) ||
       pw_loop_update_timer(loop,timer,&duration,NULL,false)<0){s.failed=true;goto cleanup;}
    s.stream=pw_stream_new_simple(loop,"cuewire-m91-test-source",
        pw_properties_new(PW_KEY_MEDIA_TYPE,"Audio",PW_KEY_MEDIA_CATEGORY,"Capture",
            PW_KEY_MEDIA_CLASS,"Audio/Source",PW_KEY_NODE_NAME,"cuewire-m91-test-source",
            PW_KEY_NODE_DESCRIPTION,"CueWire TEST (synthetic only)",
            "node.virtual","true","node.autoconnect","false","priority.session","1",NULL),
        &events,&s);
    if(!s.stream){s.failed=true;goto cleanup;}
    uint8_t bytes[512];struct spa_pod_builder b=SPA_POD_BUILDER_INIT(bytes,sizeof(bytes));
    const struct spa_pod *param=spa_format_audio_raw_build(&b,SPA_PARAM_EnumFormat,
        &SPA_AUDIO_INFO_RAW_INIT(.format=SPA_AUDIO_FORMAT_S16_LE,.rate=48000,
                                 .channels=1,.position={SPA_AUDIO_CHANNEL_MONO}));
    if(!param || pw_stream_connect(s.stream,PW_DIRECTION_OUTPUT,PW_ID_ANY,
        PW_STREAM_FLAG_MAP_BUFFERS,&param,1)<0){s.failed=true;goto cleanup;}
    if(!s.stopping && pw_main_loop_run(s.loop)<0)s.failed=true;
cleanup:
    s.stopping=true;
    if(s.stream)pw_stream_destroy(s.stream);
    pw_main_loop_destroy(s.loop);pw_deinit();alarm(0);
    bool ok=!s.failed && s.registered && (s.timed_out || s.interrupted);
    printf("{\n  \"schema\":\"cuewire-M9.1b-test-source-v1\",\n  \"ok\":%s,\n"
           "  \"registered\":%s,\n  \"streaming\":%s,\n  \"timed_out\":%s,\n"
           "  \"interrupted\":%s,\n  \"failed\":%s,\n"
           "  \"generated_frames\":%"PRIu64",\n  \"buffers\":%"PRIu64",\n"
           "  \"no_buffer\":%"PRIu64",\n  \"short_request\":%"PRIu64",\n"
           "  \"zero_requested\":%"PRIu64",\n  \"min_frames\":%u,\n  \"max_frames\":%u,\n"
           "  \"microphone_opened\":false,\n  \"live_ready\":false\n}\n",
           ok?"true":"false",s.registered?"true":"false",s.streaming?"true":"false",
           s.timed_out?"true":"false",s.interrupted?"true":"false",s.failed?"true":"false",
           s.frames,s.buffers,s.no_buffer,s.short_request,s.zero_requested,s.min_frames,s.max_frames);
    return ok?0:1;
}
#endif
