/* M9.1f: supervised dry E bridge with coordinate-safe deadline bypass.
 * No event input, audio files, speaker output or persistent settings.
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
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/prctl.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <spa/buffer/meta.h>
#include "voice_m92_active.h"
#include "voice_m98_transport.h"
#include "cuewire_capture_clock.h"
#ifdef CUEWIRE_NATIVE_DSP
#include "cuewire_dsp_worker.h"
#endif

struct session;
struct endpoint {
    struct session *s;
    struct pw_stream *stream;
    bool output,format_ok,registered,streaming;
};
struct session {
    struct pw_main_loop *loop;
    struct endpoint input,source;
    struct bridge_ring ring,raw;
    struct deadline_stats deadline;
    struct active_stats active_stats;
    struct acoustic_link link;
    bool acoustic;
    int pcm_fd;
    uint64_t sent,stamp[BRIDGE_CAP],age_count,age_min,age_max,age_max_frame;
    uint8_t pending[4096+1040];
    size_t pending_n;
    uint64_t capture_packets,wet_packets;
    uint64_t render_attempts,last_request,last_ready,last_inflight,last_pending;
    uint64_t first_pcm_ready,min_pcm_ready,min_pcm_remaining;
    uint64_t first_raw_remaining,min_raw_remaining,max_raw_remaining;
    bool last_render_started;
    bool armed,stopping,timed_out,interrupted,consumer_left,foreground;
    struct capture_clock clock;
    const char *fault;
    uint64_t prearm_frames,input_blocks,output_blocks;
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
            fprintf(stderr,"CueWire %s source registered; explicit consumer required\n",s->acoustic?"F acoustic":"E dry");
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
static uint64_t now_ns(void)
{
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t)<0)return 0;
    return (uint64_t)t.tv_sec*1000000000u+(uint64_t)t.tv_nsec;
}
static bool send_pcm(struct session *s,const uint8_t *src,uint32_t cap,
                     uint32_t offset,uint32_t n)
{
    uint64_t stamp=now_ns();
    if(!stamp || s->sent-s->raw.out>BRIDGE_CAP-n || UINT64_MAX-s->sent<n)return false;
    if(!s->acoustic && s->sent-s->ring.in>BRIDGE_CAP-n)return false;
    if(s->raw.in!=s->sent || !bridge_push(&s->raw,src,cap,offset,2*n))return false;
    if(s->acoustic){
        for(uint32_t j=0;j<n;j++)s->stamp[(s->sent+j)%BRIDGE_CAP]=stamp;
        s->sent+=n;
        bool ok=acoustic_flush(s->pcm_fd,&s->link,&s->raw);
        s->capture_packets=s->link.packets;
        return ok;
    }
    uint32_t pos=offset%cap;
    while(n){
        uint32_t k=n>512?512:n;
        uint8_t packet[1040]={'C','W','P','1'};
        for(unsigned j=0;j<4;j++)packet[4+j]=(uint8_t)(k>>(8*j));
        for(unsigned j=0;j<8;j++)packet[8+j]=(uint8_t)(s->sent>>(8*j));
        for(uint32_t j=0;j<k;j++){
            packet[16+2*j]=src[pos];packet[17+2*j]=src[pos+1];
            pos+=2;if(pos==cap)pos=0;
            s->stamp[(s->sent+j)%BRIDGE_CAP]=stamp;
        }
        size_t bytes=16+2*k;
        if(write(s->pcm_fd,packet,bytes)!=(ssize_t)bytes)return false;
        s->sent+=k;s->capture_packets++;n-=k;
    }
    return true;
}
static bool drain_wet(struct session *s)
{
    /* At most four 4096-byte reads per callback. Never block. */
    for(unsigned i=0;i<4;i++){
        uint8_t *dst=s->pending+s->pending_n;
        ssize_t got;
#ifdef CUEWIRE_NATIVE_DSP
        if(s->link.context)got=cw_worker_read(s->link.context,dst,4096);
        else
#endif
            got=read(STDIN_FILENO,dst,4096);
        if(got<0 && (errno==EAGAIN || errno==EWOULDBLOCK))return true;
        if(got<0 && errno==EINTR)continue;
        if(got<=0)return false;
        s->pending_n+=(size_t)got;
        size_t pos=0;
        while(s->pending_n-pos>=16){
            const uint8_t *p=s->pending+pos;
            uint32_t n=0;uint64_t a=0;
            for(unsigned j=0;j<4;j++)n|=(uint32_t)p[4+j]<<(8*j);
            for(unsigned j=0;j<8;j++)a|=(uint64_t)p[8+j]<<(8*j);
            if(s->acoustic && !memcmp(p,"CWR1",4)){
                if(n || !acoustic_ack(&s->link,&s->ring,&s->raw,a))return false;
                pos+=16;continue;
            }
            uint64_t limit=s->acoustic?s->link.submitted:s->sent;
            if(memcmp(p,"CWP1",4) || !n || n>512 || a!=s->ring.in ||
               a>limit || n>limit-a)return false;
            size_t bytes=16+2*n;
            if(s->pending_n-pos<bytes)break;
            if(!deadline_return(&s->ring,&s->raw,&s->deadline,p+16,n))return false;
            s->wet_packets++;pos+=bytes;
        }
        memmove(s->pending,s->pending+pos,s->pending_n-pos);
        s->pending_n-=pos;
        if(s->pending_n>=1040)return false;
    }
    return true;
}
static void process_input(struct endpoint *e,struct pw_buffer *b)
{
    struct session *s=e->s;struct spa_buffer *buf=b->buffer;
    if(!e->format_ok || !buf || buf->n_datas!=1 || !buf->datas || !buf->datas[0].chunk){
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
    int status=pw_stream_get_time_n(e->stream,&t,sizeof(t));
    const char *fault=capture_clock_observe(&s->clock,s->acoustic,s->sent,
        (struct capture_observation){
            .status=status,.num=t.rate.num,.denom=t.rate.denom,.frames=n,
            .now=t.now,.buffer_time=b->time,.size=t.size,.ticks=t.ticks
        });
    if(fault){s->clock_faults++;stop(s,fault);return;}
    if(!send_pcm(s,d->data,d->maxsize,c->offset,n)){
        stop(s,s->link.write_errno?"acoustic capture transport failed":
            s->acoustic?"raw capture capacity or coordinate fault":
            "capture pipe or outstanding PCM capacity");return;
    }
    if(pw_stream_queue_buffer(e->stream,b)<0){stop(s,"capture queue failed");return;}
    s->input_blocks++;update_size(&s->input_min,&s->input_max,n);
}
static void process_output(struct endpoint *e,struct pw_buffer *b)
{
    struct session *s=e->s;struct spa_buffer *buf=b->buffer;
    if(!e->format_ok || !buf || buf->n_datas!=1 || !buf->datas || !buf->datas[0].data ||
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
    if(!drain_wet(s)){stop(s,"invalid or closed E return transport");return;}
    uint64_t a=s->raw.out;
    s->render_attempts++;
    s->last_request=n;
    s->last_ready=s->ring.in-s->ring.out;
    s->last_inflight=s->sent-s->ring.in;
    s->last_pending=s->pending_n;
    s->last_render_started=s->raw.started;
    enum bridge_result r=s->acoustic?
        active_render(&s->ring,&s->raw,&s->deadline,&s->active_stats,d->data,(uint32_t)n):s->foreground?
        foreground_render(&s->ring,&s->raw,&s->deadline,d->data,(uint32_t)n):
        deadline_render(&s->ring,&s->raw,&s->deadline,d->data,(uint32_t)n);
    if(r==BRIDGE_FAULT){
        stop(s,s->deadline.mismatch?"E/raw PCM mismatch":
            s->deadline.raw_fault?"raw PCM deadline starvation":
            s->last_render_started?"deadline render fault":"source startup timeout");
        return;
    }
    if(r==BRIDGE_PCM){
        uint64_t remain=s->ring.in-s->ring.out;
        uint64_t raw_remain=s->raw.in-s->raw.out;
        if(!s->last_render_started){
            s->first_pcm_ready=s->last_ready;
            s->min_pcm_ready=s->last_ready;
            s->min_pcm_remaining=remain;
            s->first_raw_remaining=raw_remain;
            s->min_raw_remaining=s->max_raw_remaining=raw_remain;
        }
        if(s->last_ready<s->min_pcm_ready)s->min_pcm_ready=s->last_ready;
        if(remain<s->min_pcm_remaining)s->min_pcm_remaining=remain;
        if(raw_remain<s->min_raw_remaining)s->min_raw_remaining=raw_remain;
        if(raw_remain>s->max_raw_remaining)s->max_raw_remaining=raw_remain;
    }
    d->chunk->offset=0;d->chunk->stride=2;d->chunk->size=(uint32_t)(2*n);
    d->chunk->flags=r==BRIDGE_START?SPA_CHUNK_FLAG_EMPTY:0;b->size=n;
    if(pw_stream_queue_buffer(e->stream,b)<0){stop(s,"source queue failed");return;}
    if(r==BRIDGE_PCM){
        uint64_t t=now_ns();
        for(uint64_t j=a;j<s->raw.out;j++){
            uint64_t stamp=s->stamp[j%BRIDGE_CAP];
            if(!stamp || t<stamp){stop(s,"invalid publication clock");return;}
            uint64_t age=t-stamp;
            if(!s->age_count || age<s->age_min)s->age_min=age;
            if(age>s->age_max){s->age_max=age;s->age_max_frame=j;}
            s->age_count++;
        }
    }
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
    const char *name=e->output?"cuewire-m91-e-source":"cuewire-m91-e-capture";
    if(e->output)
        p=pw_properties_new(PW_KEY_MEDIA_TYPE,"Audio",PW_KEY_MEDIA_CATEGORY,"Capture",
            PW_KEY_MEDIA_CLASS,"Audio/Source",PW_KEY_NODE_NAME,name,
            PW_KEY_NODE_DESCRIPTION,s->acoustic?"CueWire F (acoustic)":"CueWire E (dry validation)",
            "node.virtual","true","node.autoconnect","false","priority.session","1",NULL);
    else
        p=pw_properties_new(PW_KEY_MEDIA_TYPE,"Audio",PW_KEY_MEDIA_CATEGORY,"Capture",
            PW_KEY_MEDIA_ROLE,"Communication",PW_KEY_NODE_NAME,name,
            PW_KEY_TARGET_OBJECT,serial,PW_KEY_NODE_DONT_RECONNECT,"true",
            "node.dont-fallback","true","node.dont-move","true",NULL);
    if(!p)return false;
    if(s->foreground && pw_properties_set(p,"node.latency","1024/48000")<0){
        pw_properties_free(p);return false;
    }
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
    bool native=false;
#ifdef CUEWIRE_NATIVE_DSP
    native=argc==5 && !strcmp(argv[4],"--native");
    struct cw_dsp_stats dsp={0};
#endif
    if((argc!=4 && argc!=5) || !serial_ok(argv[1]) ||
       (argc==5 && !native && strcmp(argv[4],"--acoustic"))){
        fprintf(stderr,"usage: %s PHYSICAL_OBJECT_SERIAL seconds(0=foreground,10..120) SUPERVISOR_PID [--acoustic|--native]\n",argv[0]);return 2;
    }
    char *end=NULL;long seconds=strtol(argv[2],&end,10);
    if(end==argv[2] || *end || (seconds!=0 && (seconds<10 || seconds>120)))return 2;
    if(argc==5 && seconds!=0)return 2;
    char *pid_end=NULL;
    long parent=strtol(argv[3],&pid_end,10);
    if(*pid_end || parent<=1 || parent!=getppid() ||
       prctl(PR_SET_PDEATHSIG,SIGKILL)<0 || parent!=getppid())return 2;
    int fd=-1;
    if(!native){
        struct stat st;
        if(fstat(STDIN_FILENO,&st)<0 || !S_ISFIFO(st.st_mode) ||
           fstat(STDOUT_FILENO,&st)<0 || !S_ISFIFO(st.st_mode) ||
           fpathconf(STDOUT_FILENO,_PC_PIPE_BUF)<1040)return 2;
        fd=dup(STDOUT_FILENO);
        if(fd<0 || fcntl(fd,F_SETFD,FD_CLOEXEC)<0 ||
           fcntl(fd,F_SETFL,O_NONBLOCK)<0 ||
           fcntl(STDIN_FILENO,F_SETFL,O_NONBLOCK)<0 ||
           dup2(STDERR_FILENO,STDOUT_FILENO)<0)return 2;
    }
    signal(SIGPIPE,SIG_IGN);
    if(seconds)alarm((unsigned)seconds+5);
    pw_init(NULL,NULL);
    struct session s={.pcm_fd=fd,.foreground=seconds==0,.acoustic=argc==5};
    s.input.s=s.source.s=&s;s.source.output=true;
    s.loop=pw_main_loop_new(NULL);
    if(!s.loop){pw_deinit();return 2;}
    struct pw_loop *loop=pw_main_loop_get_loop(s.loop);
    struct spa_source *timer=seconds?pw_loop_add_timer(loop,on_timer,&s):NULL;
    struct timespec duration={.tv_sec=seconds};
    if((seconds && !timer) || !pw_loop_add_signal(loop,SIGINT,on_signal,&s) ||
       !pw_loop_add_signal(loop,SIGTERM,on_signal,&s) ||
       (seconds && pw_loop_update_timer(loop,timer,&duration,NULL,false)<0)){
        s.fault="loop initialization failed";goto cleanup;
    }
#ifdef CUEWIRE_NATIVE_DSP
    if(native){
        s.link.context=cw_worker_start();
        if(!s.link.context){s.fault="cannot start native DSP thread";goto cleanup;}
        s.link.post=cw_worker_post;
    }
#endif
    if(!connect_endpoint(&s.input,argv[1]) || !connect_endpoint(&s.source,NULL)){
        s.fault="stream connection failed";goto cleanup;
    }
    if(!s.stopping && pw_main_loop_run(s.loop)<0)s.fault="main loop failed";
cleanup:
    s.stopping=true;
    if(s.source.stream)pw_stream_destroy(s.source.stream);
    if(s.input.stream)pw_stream_destroy(s.input.stream);
#ifdef CUEWIRE_NATIVE_DSP
    if(s.link.context && !cw_worker_stop(s.link.context,&dsp) && !s.fault)
        s.fault="native DSP worker fault";
#endif
    pw_main_loop_destroy(s.loop);pw_deinit();
    if(fd>=0)close(fd);
    alarm(0);
    bool ok=!s.fault && !s.ring.fault && !s.raw.fault && s.raw.started && s.raw.out>0 &&
            s.raw.in==s.sent && s.raw.out==s.deadline.wet_frames+s.deadline.dry_frames &&
            s.ring.out==s.deadline.wet_frames+s.deadline.discarded_return_frames+s.link.skipped &&
            s.age_count==s.raw.out &&
            (s.timed_out || s.interrupted || s.consumer_left);
    printf("{\n  \"schema\":\"cuewire-M9.1f-deadline-bridge-v1\",\n  \"ok\":%s,\n  \"fault\":",
           ok?"true":"false");
    if(s.fault)printf("\"%s\"",s.fault);else printf("null");
#define U64(name,value) printf(",\n  \"" name "\":%"PRIu64,(uint64_t)(value))
#define BOOL(name,value) printf(",\n  \"" name "\":%s",(value)?"true":"false")
#ifdef CUEWIRE_NATIVE_DSP
    BOOL("native_dsp",native);
    if(native){
        U64("dsp_input_frames",dsp.received);U64("dsp_output_frames",dsp.emitted);
        U64("dsp_onsets",dsp.onsets);U64("dsp_active_tiles",dsp.active_tiles);
        U64("dsp_weighted",dsp.weighted);U64("dsp_changed",dsp.changed);
        U64("dsp_peak_bypass",dsp.peaks);
    }
#endif
    BOOL("source_registered",s.source.registered);BOOL("capture_streaming",s.input.streaming);
    BOOL("source_streaming",s.source.streaming);BOOL("consumer_left",s.consumer_left);
    BOOL("timed_out",s.timed_out);BOOL("interrupted",s.interrupted);
    BOOL("foreground",s.foreground);BOOL("correction_enabled",s.acoustic);
    U64("prearm_discarded_frames",s.prearm_frames);
    U64("input_frames",s.sent);U64("returned_frames",s.ring.in-s.link.skipped);U64("output_pcm_frames",s.raw.out);
    U64("unpublished_tail_frames",s.sent-s.raw.out);
    U64("startup_silence_frames",s.ring.start_frames);
    U64("startup_silence_blocks",s.ring.start_blocks);
    U64("ring_peak_frames",s.ring.peak);U64("ring_capacity_frames",BRIDGE_CAP);
    U64("startup_reserve_frames",BRIDGE_RESERVE);
    U64("input_blocks",s.input_blocks);U64("output_blocks",s.output_blocks);
    U64("input_min_frames",s.input_min);U64("input_max_frames",s.input_max);
    U64("output_min_frames",s.output_min);U64("output_max_frames",s.output_max);
    U64("no_buffer",s.no_buffer);U64("zero_requested",s.zero_requested);
    U64("flagged_input",s.flagged_input);U64("clock_faults",s.clock_faults);
    U64("clock_warnings",s.clock.warnings);
    U64("clock_query_errors",s.clock.query_errors);
    U64("clock_rate_mismatches",s.clock.rate_mismatches);
    U64("clock_invalid_time",s.clock.invalid_time);
    U64("clock_time_skew",s.clock.time_skew);
    U64("clock_size_skew",s.clock.size_skew);
    U64("clock_repeated_ticks",s.clock.repeated);
    U64("clock_backwards_ticks",s.clock.backwards);
    U64("clock_step_mismatches",s.clock.step_changes);
    if(s.clock.last_issue){
        const struct capture_observation *o=&s.clock.last;
        printf(",\n  \"clock_last_issue\":\"%s\"",s.clock.last_issue);
        U64("clock_last_frame",s.clock.last_frame);
        printf(",\n  \"clock_last_status\":%d",o->status);
        printf(",\n  \"clock_last_now_ns\":%"PRId64,o->now);
        U64("clock_last_buffer_ns",o->buffer_time);
        U64("clock_last_rate_num",o->num);U64("clock_last_rate_denom",o->denom);
        U64("clock_last_quantum",o->size);U64("clock_last_frames",o->frames);
        U64("clock_last_tick",o->ticks);U64("clock_last_prev_tick",s.clock.last_prev_tick);
        U64("clock_last_prev_frames",s.clock.last_prev_frames);
    }
    U64("capture_backpressure_events",s.link.pressure);
    U64("acoustic_resyncs",s.link.resets);
    U64("acoustic_skipped_frames",s.link.skipped);
    U64("capture_write_errno",s.link.write_errno);
    U64("capture_packets",s.capture_packets);U64("wet_packets",s.wet_packets);
    U64("publication_age_count",s.age_count);U64("publication_age_min_ns",s.age_min);
    U64("publication_age_max_ns",s.age_max);
    U64("publication_age_max_frame",s.age_max_frame);
    U64("render_attempts",s.render_attempts);
    U64("last_render_request_frames",s.last_request);
    U64("last_render_ready_frames",s.last_ready);
    U64("last_render_inflight_frames",s.last_inflight);
    U64("last_render_pending_bytes",s.last_pending);
    BOOL("last_render_already_started",s.last_render_started);
    U64("first_pcm_ready_frames",s.first_pcm_ready);
    U64("min_pcm_ready_frames",s.min_pcm_ready);
    U64("min_pcm_remaining_frames",s.min_pcm_remaining);
    U64("foreground_initial_raw_lead_frames",s.foreground?M92_RAW_LEAD:0);
    U64("first_raw_remaining_frames",s.first_raw_remaining);
    U64("min_raw_remaining_frames",s.min_raw_remaining);
    U64("max_raw_remaining_frames",s.max_raw_remaining);
    U64("raw_ring_peak_frames",s.raw.peak);
    U64("raw_ring_remaining_frames",s.raw.in-s.raw.out);
    U64("e_published_frames",s.deadline.wet_frames);
    U64("dry_bypass_frames",s.deadline.dry_frames);
    U64("dry_bypass_blocks",s.deadline.dry_blocks);
    U64("discarded_return_frames",s.deadline.discarded_return_frames);
    U64("returned_ring_remaining_frames",s.ring.in-s.ring.out);
    U64("active_changed_frames",s.active_stats.changed);
    U64("active_tapered_frames",s.active_stats.tapered);
    BOOL("native_exact_comparison_enabled",!s.acoustic);
    BOOL("native_pcm_mismatch",s.deadline.mismatch);
    BOOL("raw_deadline_fault",s.deadline.raw_fault);
#undef BOOL
#undef U64
    printf(",\n  \"dsp_enabled\":true,\n  \"live_ready\":false\n}\n");
    return ok?0:1;
}
