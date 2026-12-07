/* M9.1c: finite native dry microphone bridge, one foreground owner.
 * No DSP, event input, audio files, speaker output or persistent settings.
 * Both process callbacks use the same main loop (no RT_PROCESS).
 */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
#include <inttypes.h>
#include <signal.h>
#include <unistd.h>
#include <time.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <spa/buffer/meta.h>
#include "voice_m91_bridge_ring.h"

struct session;
struct endpoint {
    struct session *s;
    struct pw_stream *stream;
    bool output,format_ok,registered,streaming;
};
struct session {
    struct pw_main_loop *loop;
    struct endpoint input,source;
    struct bridge_ring ring;
    bool armed,stopping,timed_out,interrupted,consumer_left,have_tick;
    const char *fault;
    uint64_t prearm_frames,input_blocks,output_blocks,prev_tick,prev_n;
    uint64_t no_buffer,zero_requested,flagged_input,clock_faults;
    uint32_t input_min,input_max,output_min,output_max;
};

static void stop(struct session *s,const char *fault)
{
    if(fault && !s->fault)s->fault=fault;
    s->stopping=true;pw_main_loop_quit(s->loop);
}
static void state(void *data,enum pw_stream_state old,enum pw_stream_state now,const char *error)
{
    struct endpoint *e=data;struct session *s=e->s;(void)old;
    if(s->stopping)return;
    if(now==PW_STREAM_STATE_PAUSED || now==PW_STREAM_STATE_STREAMING){
        if(!e->registered && e->output)
            fprintf(stderr,"CueWire DRY source registered; explicit consumer required\n");
        e->registered=true;
    }
    if(now==PW_STREAM_STATE_STREAMING)e->streaming=true;
    if(now==PW_STREAM_STATE_ERROR || (e->registered && now==PW_STREAM_STATE_UNCONNECTED)){
        if(error)fprintf(stderr,"PipeWire: %s\n",error);
        stop(s,e->output?"source disconnected":"capture disconnected");return;
    }
    if(e->streaming && now==PW_STREAM_STATE_PAUSED && s->armed){
        if(e->output){s->consumer_left=true;stop(s,NULL);}
        else stop(s,"capture paused");
    }
}
static void format(void *data,uint32_t id,const struct spa_pod *param)
{
    struct endpoint *e=data;
    if(id!=SPA_PARAM_Format || e->s->stopping)return;
    if(!param){e->format_ok=false;return;}
    struct spa_audio_info_raw info={0};
    if(spa_format_audio_raw_parse(param,&info)<0 ||
       info.format!=SPA_AUDIO_FORMAT_S16_LE || info.rate!=48000 || info.channels!=1){
        stop(e->s,"unexpected format");return;
    }
    e->format_ok=true;
}
static void update_size(uint32_t *lo,uint32_t *hi,uint32_t n)
{
    if(!*lo || n<*lo)*lo=n;
    if(n>*hi)*hi=n;
}
static void process_input(struct endpoint *e,struct pw_buffer *b)
{
    struct session *s=e->s;struct spa_buffer *buf=b->buffer;
    if(!e->format_ok || !buf || buf->n_datas!=1 || !buf->datas[0].chunk){
        stop(s,"invalid capture buffer");return;
    }
    struct spa_data *d=&buf->datas[0];struct spa_chunk *c=d->chunk;
    if(!d->data || !d->maxsize || d->maxsize%2 || c->offset%2 ||
       !c->size || c->size%2 || c->size>d->maxsize || c->size/2>BRIDGE_CAP ||
       (c->stride!=0 && c->stride!=2)){
        stop(s,"invalid capture chunk");return;
    }
    uint32_t n=c->size/2;b->size=n;
    if(!s->armed){
        s->prearm_frames+=n;
        if(pw_stream_queue_buffer(e->stream,b)<0)stop(s,"capture queue failed");
        return;
    }
    struct spa_meta_header *h=spa_buffer_find_meta_data(buf,SPA_META_Header,sizeof(*h));
    if((c->flags&(SPA_CHUNK_FLAG_EMPTY|SPA_CHUNK_FLAG_CORRUPTED)) ||
       (h && (h->flags&(SPA_META_HEADER_FLAG_DISCONT|SPA_META_HEADER_FLAG_CORRUPTED)))){
        s->flagged_input++;stop(s,"flagged capture chunk");return;
    }
    struct pw_time t={0};
    if(pw_stream_get_time_n(e->stream,&t,sizeof(t))<0 ||
       t.rate.num!=1 || t.rate.denom!=48000 || t.now<=0 ||
       b->time!=(uint64_t)t.now || t.size!=n ||
       (s->have_tick && (t.ticks<=s->prev_tick || t.ticks-s->prev_tick!=s->prev_n))){
        s->clock_faults++;stop(s,"capture graph coordinate mismatch");return;
    }
    s->have_tick=true;s->prev_tick=t.ticks;s->prev_n=n;
    if(!bridge_push(&s->ring,d->data,d->maxsize,c->offset,c->size)){
        stop(s,"capture ring overflow or invalid input");return;
    }
    if(pw_stream_queue_buffer(e->stream,b)<0){stop(s,"capture queue failed");return;}
    s->input_blocks++;update_size(&s->input_min,&s->input_max,n);
}
static void process_output(struct endpoint *e,struct pw_buffer *b)
{
    struct session *s=e->s;struct spa_buffer *buf=b->buffer;
    if(!e->format_ok || !buf || buf->n_datas!=1 || !buf->datas[0].data ||
       !buf->datas[0].chunk || buf->datas[0].maxsize<2){
        stop(s,"invalid source buffer");return;
    }
    struct spa_data *d=&buf->datas[0];
    uint64_t cap=d->maxsize/2,n=b->requested;
    if(!n){s->zero_requested++;n=cap<1024?cap:1024;}
    if(!n || n>cap || n>BRIDGE_CAP-BRIDGE_RESERVE){
        stop(s,"source request exceeds capacity");return;
    }
    s->armed=true;
    enum bridge_result r=bridge_render(&s->ring,d->data,(uint32_t)n);
    if(r==BRIDGE_FAULT){stop(s,"source ring starvation or startup timeout");return;}
    d->chunk->offset=0;d->chunk->stride=2;d->chunk->size=(uint32_t)(2*n);
    d->chunk->flags=r==BRIDGE_START?SPA_CHUNK_FLAG_EMPTY:0;b->size=n;
    if(pw_stream_queue_buffer(e->stream,b)<0){stop(s,"source queue failed");return;}
    s->output_blocks++;update_size(&s->output_min,&s->output_max,(uint32_t)n);
}
static void process(void *data)
{
    struct endpoint *e=data;struct session *s=e->s;
    if(s->stopping)return;
    struct pw_buffer *b=pw_stream_dequeue_buffer(e->stream);
    if(!b){s->no_buffer++;stop(s,"no PipeWire buffer");return;}
    if(e->output)process_output(e,b);else process_input(e,b);
}
static const struct pw_stream_events events={
    PW_VERSION_STREAM_EVENTS,.state_changed=state,.param_changed=format,.process=process
};
static void on_signal(void *data,int sig)
{
    struct session *s=data;(void)sig;s->interrupted=true;stop(s,NULL);
}
static void on_timer(void *data,uint64_t n)
{
    struct session *s=data;(void)n;s->timed_out=true;stop(s,NULL);
}
static bool connect_endpoint(struct endpoint *e,const char *serial)
{
    struct session *s=e->s;struct pw_loop *loop=pw_main_loop_get_loop(s->loop);
    struct pw_properties *p;
    const char *name=e->output?"cuewire-m91-dry-source":"cuewire-m91-dry-capture";
    if(e->output)
        p=pw_properties_new(PW_KEY_MEDIA_TYPE,"Audio",PW_KEY_MEDIA_CATEGORY,"Capture",
            PW_KEY_MEDIA_CLASS,"Audio/Source",PW_KEY_NODE_NAME,name,
            PW_KEY_NODE_DESCRIPTION,"CueWire DRY (physical microphone, no DSP)",
            "node.virtual","true","node.autoconnect","false","priority.session","1",NULL);
    else
        p=pw_properties_new(PW_KEY_MEDIA_TYPE,"Audio",PW_KEY_MEDIA_CATEGORY,"Capture",
            PW_KEY_MEDIA_ROLE,"Communication",PW_KEY_NODE_NAME,name,
            PW_KEY_TARGET_OBJECT,serial,PW_KEY_NODE_DONT_RECONNECT,"true",
            "node.dont-fallback","true","node.dont-move","true",NULL);
    if(!p)return false;
    e->stream=pw_stream_new_simple(loop,name,p,&events,e);
    if(!e->stream)return false;
    uint8_t bytes[512];struct spa_pod_builder b=SPA_POD_BUILDER_INIT(bytes,sizeof(bytes));
    const struct spa_pod *param=spa_format_audio_raw_build(&b,SPA_PARAM_EnumFormat,
        &SPA_AUDIO_INFO_RAW_INIT(.format=SPA_AUDIO_FORMAT_S16_LE,.rate=48000,
                                 .channels=1,.position={SPA_AUDIO_CHANNEL_MONO}));
    return param && pw_stream_connect(e->stream,e->output?PW_DIRECTION_OUTPUT:PW_DIRECTION_INPUT,
        PW_ID_ANY,PW_STREAM_FLAG_MAP_BUFFERS|(e->output?0:PW_STREAM_FLAG_AUTOCONNECT),&param,1)>=0;
}
static bool serial_ok(const char *s)
{
    if(*s<'1' || *s>'9')return false;
    uint64_t v=0;
    for(;*s;s++){
        if(*s<'0' || *s>'9' || v>(UINT64_MAX-(unsigned)(*s-'0'))/10)return false;
        v=v*10+(unsigned)(*s-'0');
    }
    return true;
}
int main(int argc,char **argv)
{
    if(argc!=3 || !serial_ok(argv[1])){
        fprintf(stderr,"usage: %s PHYSICAL_OBJECT_SERIAL seconds(10..120)\n",argv[0]);return 2;
    }
    char *end=NULL;long seconds=strtol(argv[2],&end,10);
    if(*end || seconds<10 || seconds>120)return 2;
    alarm((unsigned)seconds+5);
    pw_init(NULL,NULL);
    struct session s={0};
    s.input.s=s.source.s=&s;s.source.output=true;
    s.loop=pw_main_loop_new(NULL);
    if(!s.loop){pw_deinit();return 2;}
    struct pw_loop *loop=pw_main_loop_get_loop(s.loop);
    struct spa_source *timer=pw_loop_add_timer(loop,on_timer,&s);
    struct timespec duration={.tv_sec=seconds};
    if(!timer || !pw_loop_add_signal(loop,SIGINT,on_signal,&s) ||
       !pw_loop_add_signal(loop,SIGTERM,on_signal,&s) ||
       pw_loop_update_timer(loop,timer,&duration,NULL,false)<0){
        s.fault="loop initialization failed";goto cleanup;
    }
    if(!connect_endpoint(&s.input,argv[1]) || !connect_endpoint(&s.source,NULL)){
        s.fault="stream connection failed";goto cleanup;
    }
    if(!s.stopping && pw_main_loop_run(s.loop)<0)s.fault="main loop failed";
cleanup:
    s.stopping=true;
    if(s.source.stream)pw_stream_destroy(s.source.stream);
    if(s.input.stream)pw_stream_destroy(s.input.stream);
    pw_main_loop_destroy(s.loop);pw_deinit();alarm(0);
    bool ok=!s.fault && !s.ring.fault && s.ring.started && s.ring.out>0 &&
            (s.timed_out || s.interrupted || s.consumer_left);
    printf("{\n  \"schema\":\"cuewire-M9.1c-dry-bridge-v1\",\n  \"ok\":%s,\n  \"fault\":",
           ok?"true":"false");
    if(s.fault)printf("\"%s\"",s.fault);else printf("null");
#define U64(name,value) printf(",\n  \"" name "\":%"PRIu64,(uint64_t)(value))
#define BOOL(name,value) printf(",\n  \"" name "\":%s",(value)?"true":"false")
    BOOL("source_registered",s.source.registered);BOOL("capture_streaming",s.input.streaming);
    BOOL("source_streaming",s.source.streaming);BOOL("consumer_left",s.consumer_left);
    BOOL("timed_out",s.timed_out);BOOL("interrupted",s.interrupted);
    U64("prearm_discarded_frames",s.prearm_frames);
    U64("input_frames",s.ring.in);U64("output_pcm_frames",s.ring.out);
    U64("unpublished_tail_frames",s.ring.in-s.ring.out);
    U64("startup_silence_frames",s.ring.start_frames);
    U64("startup_silence_blocks",s.ring.start_blocks);
    U64("ring_peak_frames",s.ring.peak);U64("ring_capacity_frames",BRIDGE_CAP);
    U64("input_blocks",s.input_blocks);U64("output_blocks",s.output_blocks);
    U64("input_min_frames",s.input_min);U64("input_max_frames",s.input_max);
    U64("output_min_frames",s.output_min);U64("output_max_frames",s.output_max);
    U64("no_buffer",s.no_buffer);U64("zero_requested",s.zero_requested);
    U64("flagged_input",s.flagged_input);U64("clock_faults",s.clock_faults);
#undef BOOL
#undef U64
    printf(",\n  \"dsp_enabled\":false,\n  \"live_ready\":false\n}\n");
    return ok?0:1;
}
