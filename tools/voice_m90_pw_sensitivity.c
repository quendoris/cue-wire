/* M9.0f: frozen-offset peak threshold comparison with shifted controls.
 * Ephemeral PCM and explicit evdev input; no audio recording, key codes, playback or persistent settings.
 * Build with -DCUEWIRE_SELFTEST to exercise statistics without PipeWire.
 */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#include <time.h>

/* Accept explicit ALSA node names or decimal object.serial (not object.id).
 * Numeric selection is validated against the live source registry by the
 * operator/launcher before execution; no automatic default selection.
 */
static bool valid_target(const char *s)
{
    if (strncmp(s,"alsa_input.",11)==0 && s[11]) return true;
    if (*s<'1' || *s>'9') return false;
    uint64_t v=0;
    for (; *s; s++) {
        if (*s<'0' || *s>'9') return false;
        unsigned digit=(unsigned)(*s-'0');
        if (v>(UINT64_MAX-digit)/10) return false;
        v=v*10+digit;
    }
    return true;
}

struct range { uint64_t count; int64_t min, max; };
static void add(struct range *r, int64_t x)
{
    if (!r->count || x < r->min) r->min = x;
    if (!r->count || x > r->max) r->max = x;
    r->count++;
}
struct stats {
    uint64_t buffers, frames, headers, missing_headers, invalid_pts;
    uint64_t zero_pts, discont, pts_nonincreasing, pts_residual_overflow;
    uint64_t empty, invalid_buffers, callbacks, no_buffer, time_errors;
    uint64_t time_valid, rate_changes, ticks_backwards, ticks_equal;
    uint32_t rate_num, rate_denom, prev_frames;
    uint64_t prev_ticks;
    int64_t prev_pts;
    bool prev_pts_valid, prev_time_valid;
    struct range frames_per_buffer, pts_step_scaled, pts_age_ns;
    struct range query_span_ns, graph_age_ns, graph_delay_ticks;
    struct range graph_queued, graph_buffered;
};

static void pts_observe(struct stats *s, uint32_t n, bool header,
                        bool valid, bool discont, int64_t pts, int64_t now)
{
    s->buffers++;
    s->frames += n;
    add(&s->frames_per_buffer, n);
    if (header) s->headers++; else s->missing_headers++;
    if (discont) s->discont++;
    if (header && !valid) s->invalid_pts++;
    if (valid) {
        if (pts == 0) s->zero_pts++;
        add(&s->pts_age_ns, now-pts);
        if (s->prev_pts_valid && !discont) {
            if (pts <= s->prev_pts) s->pts_nonincreasing++;
            else {
                /* Exact signed residual in ns*48000, NOT drift proof. */
                __int128 delta = (__int128)(pts-s->prev_pts)*48000
                               - (__int128)s->prev_frames*1000000000;
                if (delta < INT64_MIN || delta > INT64_MAX)
                    s->pts_residual_overflow++;
                else add(&s->pts_step_scaled, (int64_t)delta);
            }
        }
    }
    s->prev_pts_valid = valid;
    s->prev_pts = pts;
    s->prev_frames = n;
}

static void graph_observe(struct stats *s, int64_t before, int64_t after,
                          int64_t now, uint32_t num, uint32_t denom,
                          uint64_t ticks, int64_t delay,
                          uint64_t queued, uint64_t buffered)
{
    if (before < 0 || after < before || now < 0 || !num || !denom ||
        queued > INT64_MAX || buffered > INT64_MAX) {
        s->time_errors++;
        s->prev_time_valid = false;
        return;
    }
    if (s->prev_time_valid) {
        if (num != s->rate_num || denom != s->rate_denom) s->rate_changes++;
        else if (ticks < s->prev_ticks) s->ticks_backwards++;
        else if (ticks == s->prev_ticks) s->ticks_equal++;
    }
    s->time_valid++;
    s->rate_num=num; s->rate_denom=denom;
    s->prev_ticks=ticks; s->prev_time_valid=true;
    add(&s->query_span_ns, after-before);
    add(&s->graph_age_ns, after-now);
    add(&s->graph_delay_ticks, delay);
    add(&s->graph_queued, (int64_t)queued);
    add(&s->graph_buffered, (int64_t)buffered);
}

#ifdef CUEWIRE_SELFTEST
#include <assert.h>
int main(void)
{
    assert(valid_target("alsa_input.pci-0000_00_1f.3.analog-stereo"));
    assert(valid_target("123"));
    assert(valid_target("18446744073709551615"));
    assert(!valid_target("18446744073709551616"));
    assert(!valid_target("alsa_input."));
    assert(!valid_target("0"));
    assert(!valid_target("-1"));
    assert(!valid_target("12 "));
    assert(!valid_target("alsa_output.test"));
    struct stats s={0};
    pts_observe(&s,480,true,true,false,1000000000,1010000000);
    pts_observe(&s,480,true,true,false,1010000000,1020000000);
    assert(s.pts_step_scaled.count==1 && s.pts_step_scaled.min==0);
    pts_observe(&s,480,true,true,false,1020000001,1030000000);
    assert(s.pts_step_scaled.max==48000);
    pts_observe(&s,480,true,true,true,1030000000,1040000000);
    pts_observe(&s,480,false,false,false,0,1050000000);
    pts_observe(&s,480,true,true,false,1050000000,1060000000);
    pts_observe(&s,480,true,true,false,1050000000,1060000000);
    assert(s.frames==3360 && s.headers==6 && s.missing_headers==1);
    assert(s.discont==1 && s.pts_nonincreasing==1 && s.pts_step_scaled.count==2);
    graph_observe(&s,100,120,90,1,48000,480,480,0,0);
    graph_observe(&s,200,230,190,1,48000,480,480,0,0);
    graph_observe(&s,300,320,290,1,48000,479,480,0,0);
    graph_observe(&s,400,420,390,1,44100,500,480,0,0);
    graph_observe(&s,500,520,490,0,48000,500,480,0,0);
    assert(s.time_valid==4 && s.time_errors==1 && s.ticks_equal==1);
    assert(s.ticks_backwards==1 && s.rate_changes==1);
    assert(s.query_span_ns.min==20 && s.query_span_ns.max==30);
    puts("M9.0a metadata arithmetic selftest: OK");
    return 0;
}
#else
#include <signal.h>
#include <unistd.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <spa/param/buffers.h>
#include <spa/buffer/meta.h>
#include "voice_m90_cycle.h"
#include "voice_m90_ingest.h"
#include "voice_m90_sensitivity.h"
#include <errno.h>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <linux/input.h>

struct probe {
    struct pw_main_loop *loop;
    struct pw_stream *stream;
    struct stats s;
    struct cycle_stats cycle;
    struct ingest_stats ingest;
    uint64_t sink_frames,sink_blocks,flagged_chunks;
    bool sink_fault;
    struct calibration *cal;
    int event_fd;
    int64_t arm_ns,cycle_ns;
    uint64_t cycle_start,prearm_events,repeats;
    struct range event_read_lag;
    bool event_fault;
    bool format_ok, streaming, stopping, timed_out, interrupted, failed;
    bool meta_request_failed;
};

static int64_t monotonic(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)<0) return -1;
    return (int64_t)t.tv_sec*1000000000+t.tv_nsec;
}

static void stop(struct probe *p, bool failed)
{
    p->failed |= failed;
    p->stopping=true;
    pw_main_loop_quit(p->loop);
}

static void state_changed(void *data, enum pw_stream_state old,
                          enum pw_stream_state state, const char *error)
{
    struct probe *p=data;
    (void)old;
    if (p->stopping) return;
    if (state == PW_STREAM_STATE_STREAMING) p->streaming=true;
    if (state == PW_STREAM_STATE_ERROR ||
        (p->streaming && state == PW_STREAM_STATE_UNCONNECTED)) {
        fprintf(stderr,"capture stream stopped: %s\n",error?error:"disconnected");
        stop(p,true);
    }
}

static void format_changed(void *data, uint32_t id, const struct spa_pod *param)
{
    struct probe *p=data;
    struct spa_audio_info_raw info={0};
    if (id!=SPA_PARAM_Format || p->stopping) return;
    if (!param) { p->format_ok=false; return; }
    if (spa_format_audio_raw_parse(param,&info)<0 ||
        info.format!=SPA_AUDIO_FORMAT_S16_LE || info.rate!=48000 || info.channels!=1) {
        fprintf(stderr,"unexpected negotiated PCM format\n");
        stop(p,true);
        return;
    }
    p->format_ok=true;
    uint8_t bytes[256];
    struct spa_pod_builder b=SPA_POD_BUILDER_INIT(bytes,sizeof(bytes));
    const struct spa_pod *meta=spa_pod_builder_add_object(&b,
        SPA_TYPE_OBJECT_ParamMeta,SPA_PARAM_Meta,
        SPA_PARAM_META_type,SPA_POD_Id(SPA_META_Header),
        SPA_PARAM_META_size,SPA_POD_Int(sizeof(struct spa_meta_header)));
    if (!meta || pw_stream_update_params(p->stream,&meta,1)<0)
        p->meta_request_failed=true;
}

/* Only event class and timestamp leave this ephemeral kernel read buffer.
 * No EVIOCGRAB, no code/identity inspection except SYN_DROPPED.
 */
static bool drain_events(struct probe *p)
{
    for(unsigned batch=0;batch<8;batch++){
        struct input_event ev[64];
        ssize_t bytes=read(p->event_fd,ev,sizeof(ev));
        if(bytes<0 && (errno==EAGAIN || errno==EWOULDBLOCK))return true;
        if(bytes<0 && errno==EINTR)continue;
        if(bytes<=0 || bytes%(ssize_t)sizeof(ev[0]))return false;
        int64_t now=monotonic();
        if(now<0)return false;
        for(size_t j=0;j<(size_t)bytes/sizeof(ev[0]);j++){
            struct input_event *e=&ev[j];
            if(e->type==EV_SYN && e->code==SYN_DROPPED)return false;
            if(e->type!=EV_KEY)continue;
            if(e->value==2){p->repeats++;continue;}
            if(e->value!=0 && e->value!=1)return false;
            __int128 t=(__int128)e->input_event_sec*1000000000+
                       (__int128)e->input_event_usec*1000;
            if(e->input_event_usec<0 || e->input_event_usec>=1000000 ||
               t<0 || t>now)return false;
            if(t<p->arm_ns){p->prearm_events++;continue;}
            if(!cal_event_add(p->cal,(int64_t)t,(unsigned)e->value))return false;
            add(&p->event_read_lag,now-(int64_t)t);
        }
    }
    return false; /* Explicitly reject a saturated acquisition batch. */
}
static void discard_block(void *data,uint64_t start,const uint8_t *pcm,uint32_t n)
{
    struct probe *p=data;
    if (!pcm || start!=p->sink_frames || !n || n>INGEST_BLOCK)
        p->sink_fault=true;
    if(start<p->cycle_start || !cal_pcm(p->cal,p->cycle_ns,start-p->cycle_start,pcm,n))p->sink_fault=true;
    p->sink_frames+=n;p->sink_blocks++;
}

static void process(void *data)
{
    struct probe *p=data;
    struct stats *s=&p->s;
    if (p->stopping) return;
    s->callbacks++;
    if(!drain_events(p)){p->event_fault=true;stop(p,true);return;}
    struct pw_buffer *b=pw_stream_dequeue_buffer(p->stream);
    if (!b) { s->no_buffer++; cycle_break(&p->cycle); ingest_break(&p->ingest); stop(p,true); return; }
    struct spa_buffer *buf=b->buffer;
    int64_t before=monotonic();
    struct pw_time t={0};
    int rc=pw_stream_get_time_n(p->stream,&t,sizeof(t));
    int64_t after=monotonic();
    if (rc<0) { s->time_errors++; s->prev_time_valid=false; }
    else graph_observe(s,before,after,t.now,t.rate.num,t.rate.denom,
                       t.ticks,t.delay,t.queued,t.buffered);
    /* Read mapped PCM only in this callback; do not retain it. */
    if (!p->format_ok || before<0 || after<before || !buf || buf->n_datas!=1 ||
        !buf->datas[0].chunk || buf->datas[0].chunk->size>buf->datas[0].maxsize ||
        buf->datas[0].chunk->size%2 ||
        (buf->datas[0].chunk->stride!=0 && buf->datas[0].chunk->stride!=2)) {
        s->invalid_buffers++; s->prev_pts_valid=false; cycle_break(&p->cycle); ingest_break(&p->ingest);
    } else {
        uint32_t n=buf->datas[0].chunk->size/2;
        b->size=n;
        if (!n) { s->empty++; s->prev_pts_valid=false; cycle_break(&p->cycle); ingest_break(&p->ingest); p->sink_fault=true; }
        else {
            struct spa_meta_header *h=spa_buffer_find_meta_data(
                buf,SPA_META_Header,sizeof(struct spa_meta_header));
            bool valid=h && h->pts!=SPA_TIME_INVALID && h->pts>=0;
            pts_observe(s,n,h!=NULL,valid,h && (h->flags&SPA_META_HEADER_FLAG_DISCONT),
                        valid?h->pts:0,after);
            if (h && (h->flags&SPA_META_HEADER_FLAG_DISCONT)) cycle_break(&p->cycle);
            if (rc<0 || before<0 || after<before) cycle_break(&p->cycle);
            else cycle_observe(&p->cycle,n,t.ticks,t.now,b->time,after,t.size,t.rate.num,t.rate.denom);
            struct spa_data *d=&buf->datas[0];
            bool flagged=(d->chunk->flags&(SPA_CHUNK_FLAG_EMPTY|SPA_CHUNK_FLAG_CORRUPTED))
                || (h && (h->flags&(SPA_META_HEADER_FLAG_DISCONT|SPA_META_HEADER_FLAG_CORRUPTED)));
            if (flagged) { p->flagged_chunks++; ingest_break(&p->ingest); }
            else {
                bool timing=rc>=0 && before>=0 && after>=before &&
                    t.rate.num==1 && t.rate.denom==48000 && t.now>0 &&
                    b->time==(uint64_t)t.now && t.size==n;
                ingest_clock(&p->ingest,p->ingest.frames,t.ticks,t.now,timing);
                p->cycle_start=p->ingest.frames;p->cycle_ns=t.now;
                if (!timing || p->ingest.epochs!=1 || p->ingest.clock_breaks) p->sink_fault=true;
                else if (!ingest_pcm(&p->ingest,d->data,d->maxsize,d->chunk->offset,
                                d->chunk->size,discard_block,p)) ingest_break(&p->ingest);
            }
        }
    }
    if (pw_stream_queue_buffer(p->stream,b)<0 || s->invalid_buffers || p->flagged_chunks || p->ingest.rejected || p->sink_fault)
        stop(p,true);
}

static void on_signal(void *data, int sig)
{
    struct probe *p=data; (void)sig;
    p->interrupted=true; stop(p,false);
}
static void on_timer(void *data, uint64_t expirations)
{
    struct probe *p=data; (void)expirations;
    p->timed_out=true; stop(p,false);
}

static const struct pw_stream_events events={
    PW_VERSION_STREAM_EVENTS,
    .state_changed=state_changed,
    .param_changed=format_changed,
    .process=process,
};

static void print_range(const char *key,const struct range *r)
{
    printf(",\n  \"%s\":{\"count\":%"PRIu64,key,r->count);
    if (r->count) printf(",\"min\":%"PRId64",\"max\":%"PRId64,r->min,r->max);
    else printf(",\"min\":null,\"max\":null");
    printf("}");
}

int main(int argc,char **argv)
{
    if (argc!=4 || !valid_target(argv[1]) || strncmp(argv[3],"/dev/input/",11)!=0) {
        fprintf(stderr,"usage: %s alsa_input.NODE_NAME|OBJECT_SERIAL seconds(5..60) /dev/input/KEYBOARD\n",argv[0]);
        return 2;
    }
    char *end=NULL;
    long seconds=strtol(argv[2],&end,10);
    if (*end || seconds<5 || seconds>60) return 2;
    /* Independent process alarm: covers a stalled initialization/loop. */
    alarm((unsigned)seconds+5);
    pw_init(NULL,NULL);
    struct probe p={0};
    p.event_fd=open(argv[3],O_RDONLY|O_NONBLOCK|O_CLOEXEC);
    int clock_id=CLOCK_MONOTONIC;
    unsigned long capabilities=0;
    if(p.event_fd<0 || ioctl(p.event_fd,EVIOCGBIT(0,sizeof(capabilities)),&capabilities)<0 ||
       !(capabilities&(1UL<<EV_KEY)) || ioctl(p.event_fd,EVIOCSCLOCKID,&clock_id)<0){
        fprintf(stderr,"Cannot open selected evdev source or establish monotonic clock; no permission changes.\n");
        if(p.event_fd>=0)close(p.event_fd);
        pw_deinit();return 2;
    }
    p.arm_ns=monotonic();
    p.cal=calloc(1,sizeof(*p.cal));
    p.loop=pw_main_loop_new(NULL);
    if(!p.loop || !p.cal || p.arm_ns<0){
        if(p.loop)pw_main_loop_destroy(p.loop);
        free(p.cal);close(p.event_fd);pw_deinit();return 2;
    }
    struct pw_loop *loop=pw_main_loop_get_loop(p.loop);
    struct spa_source *timer=pw_loop_add_timer(loop,on_timer,&p);
    if (!timer || !pw_loop_add_signal(loop,SIGINT,on_signal,&p) ||
        !pw_loop_add_signal(loop,SIGTERM,on_signal,&p)) { p.failed=true; goto cleanup; }
    struct timespec duration={.tv_sec=seconds};
    if (pw_loop_update_timer(loop,timer,&duration,NULL,false)<0) {
        p.failed=true; goto cleanup;
    }
    p.stream=pw_stream_new_simple(loop,"cuewire-m90-sensitivity",
        pw_properties_new(PW_KEY_MEDIA_TYPE,"Audio",PW_KEY_MEDIA_CATEGORY,"Capture",
            PW_KEY_MEDIA_ROLE,"Communication",PW_KEY_NODE_NAME,"cuewire-m90-sensitivity",
            PW_KEY_TARGET_OBJECT,argv[1],PW_KEY_NODE_DONT_RECONNECT,"true",
            "node.dont-fallback","true",
            "node.dont-move","true",NULL),&events,&p);
    if (!p.stream) { p.failed=true; goto cleanup; }
    uint8_t bytes[512];
    struct spa_pod_builder b=SPA_POD_BUILDER_INIT(bytes,sizeof(bytes));
    const struct spa_pod *param=spa_format_audio_raw_build(&b,SPA_PARAM_EnumFormat,
        &SPA_AUDIO_INFO_RAW_INIT(.format=SPA_AUDIO_FORMAT_S16_LE,.rate=48000,
                                 .channels=1,.position={SPA_AUDIO_CHANNEL_MONO}));
    if (!param || pw_stream_connect(p.stream,PW_DIRECTION_INPUT,PW_ID_ANY,
                                     PW_STREAM_FLAG_AUTOCONNECT|PW_STREAM_FLAG_MAP_BUFFERS,&param,1)<0) {
        p.failed=true; goto cleanup;
    }
    if (!p.stopping && pw_main_loop_run(p.loop)<0) p.failed=true;
cleanup:
    p.stopping=true;
    if(p.timed_out && !p.failed && !drain_events(&p)){p.event_fault=true;p.failed=true;}
    close(p.event_fd);
    if (p.stream) pw_stream_destroy(p.stream);
    pw_main_loop_destroy(p.loop);
    pw_deinit();
    /* Frozen from the preceding physical run; index 0 release, 1 press.
     * Do not refit these values from this session.
     */
    const int64_t fixed[2]={-14939146,1398177};
    struct cal_result result[2]={{0}};
    struct sens_result sensitivity={0};
    if(!p.failed && (!cal_validate(p.cal,result,fixed) ||
                     !sens_compare(p.cal,fixed,&sensitivity)))p.failed=true;
    if(!p.failed)for(unsigned k=0;k<2;k++){
        struct sens_stat *r=&sensitivity.real[k][0];
        if(r->eligible!=result[k].isolated || r->strong!=result[k].holdout ||
           r->within!=result[k].within_12ms ||
           (r->strong && (r->lo!=result[k].residual_min || r->hi!=result[k].residual_max)))
            p.failed=true;
    }
    struct stats *s=&p.s;
    bool ok=!p.failed && p.timed_out && p.streaming && s->frames>0 &&
        s->frames==p.ingest.frames && p.ingest.frames==p.sink_frames && p.ingest.blocks==p.sink_blocks;
    printf("{\n  \"schema\":\"cuewire-M9.0f-sensitivity-v1\",\n  \"ok\":%s",
           ok?"true":"false");
    printf(",\n  \"interrupted\":%s,\n  \"timed_out\":%s,\n  \"failed\":%s",
           p.interrupted?"true":"false",p.timed_out?"true":"false",p.failed?"true":"false");
    printf(",\n  \"meta_request_failed\":%s",p.meta_request_failed?"true":"false");
#define FIELD(name) printf(",\n  \"" #name "\":%"PRIu64,s->name)
    FIELD(buffers); FIELD(frames); FIELD(headers); FIELD(missing_headers);
    FIELD(invalid_pts); FIELD(zero_pts); FIELD(discont); FIELD(pts_nonincreasing);
    FIELD(pts_residual_overflow); FIELD(empty); FIELD(invalid_buffers);
    FIELD(callbacks); FIELD(no_buffer); FIELD(time_errors); FIELD(time_valid);
    FIELD(rate_changes); FIELD(ticks_backwards); FIELD(ticks_equal);
#undef FIELD
    printf(",\n  \"last_graph_rate_num\":%u,\n  \"last_graph_rate_denom\":%u",
           s->rate_num,s->rate_denom);
    print_range("frames_per_buffer",&s->frames_per_buffer);
    print_range("pts_step_residual_ns_times_48000",&s->pts_step_scaled);
    print_range("callback_minus_pts_ns_unverified_domain",&s->pts_age_ns);
    print_range("time_query_span_ns",&s->query_span_ns);
    print_range("callback_minus_graph_now_ns",&s->graph_age_ns);
    print_range("graph_delay_ticks",&s->graph_delay_ticks);
    print_range("graph_queued_raw_units",&s->graph_queued);
    print_range("graph_buffered_frames",&s->graph_buffered);
    struct cycle_stats *c=&p.cycle;
#define CYCLE_FIELD(name) printf(",\n  \"cycle_" #name "\":%"PRIu64,c->name)
    CYCLE_FIELD(pairs); CYCLE_FIELD(rejected); CYCLE_FIELD(breaks);
    CYCLE_FIELD(tick_mismatch); CYCLE_FIELD(size_mismatch); CYCLE_FIELD(backwards);
    CYCLE_FIELD(overflows);
#undef CYCLE_FIELD
#define CYCLE_RANGE(key,member) do { \
    struct range r={.count=c->member.count,.min=c->member.min,.max=c->member.max}; \
    print_range(key,&r); \
} while(0)
    CYCLE_RANGE("cycle_tick_step_minus_previous_frames",tick_minus_frames);
    CYCLE_RANGE("cycle_buffer_step_residual_ns_times_48000",buffer_step_scaled);
    CYCLE_RANGE("cycle_graph_step_residual_ns_times_48000",graph_step_scaled);
    CYCLE_RANGE("graph_now_minus_buffer_cycle_ns",graph_minus_buffer_ns);
    CYCLE_RANGE("callback_minus_buffer_cycle_ns",callback_minus_buffer_ns);
#undef CYCLE_RANGE
    struct ingest_stats *g=&p.ingest;
#define INGEST_FIELD(name) printf(",\n  \"ingest_" #name "\":%"PRIu64,g->name)
    INGEST_FIELD(frames); INGEST_FIELD(blocks); INGEST_FIELD(short_blocks);
    INGEST_FIELD(outside_range); INGEST_FIELD(rail_samples); INGEST_FIELD(rejected);
    INGEST_FIELD(epochs); INGEST_FIELD(clock_breaks); INGEST_FIELD(clock_pairs);
    INGEST_FIELD(residual_overflows);
#undef INGEST_FIELD
    printf(",\n  \"ingest_peak_abs\":%u,\n  \"sink_frames\":%"PRIu64",\n  \"sink_blocks\":%"PRIu64",\n  \"flagged_chunks\":%"PRIu64,
        g->peak_abs,p.sink_frames,p.sink_blocks,p.flagged_chunks);
    struct range epoch={g->epoch_residual.count,g->epoch_residual.min,g->epoch_residual.max};
    print_range("epoch_residual_ns_times_48000",&epoch);
    for(unsigned k=0;k<4;k++){
        char key[64];snprintf(key,sizeof(key),"lag_%u_residual_ns_times_48000",k+1);
        struct ingest_range *v=&g->local_residual[k];
        struct range r={v->count,v->min,v->max};print_range(key,&r);
    }
    printf(",\n  \"calibration_features\":%u,\n  \"anonymous_events\":%u,\n  \"repeats_ignored\":%"PRIu64",\n  \"prearm_events_ignored\":%"PRIu64",\n  \"event_fault\":%s",
        p.cal->nf,p.cal->ne,p.repeats,p.prearm_events,p.event_fault?"true":"false");
    print_range("event_read_lag_ns",&p.event_read_lag);
    printf(",\n  \"offsets_frozen\":true,\n  \"validation\":{");
    for(unsigned k=0;k<2;k++){
        struct cal_result *r=&result[k];
        printf("%s\n    \"%s\":{\"isolated\":%u,\"crowded\":%u,\"edge\":%u,\"weak\":%u,\"train\":%u,\"holdout\":%u",
            k?",":"",k?"press":"release",r->isolated,r->crowded,r->edge,r->weak,r->train,r->holdout);
        if(ok)printf(",\"offset_ns\":%"PRId64,r->offset);
        else printf(",\"offset_ns\":null");
        if(ok && r->holdout)
            printf(",\"holdout_residual_min_ns\":%"PRId64",\"holdout_residual_max_ns\":%"PRId64",\"within_12ms\":%u",r->residual_min,r->residual_max,r->within_12ms);
        else printf(",\"holdout_residual_min_ns\":null,\"holdout_residual_max_ns\":null,\"within_12ms\":null");
        printf(",\"within_12ms_of_all_isolated\":");
        if(ok && r->isolated)printf("{\"numerator\":%u,\"denominator\":%u}",r->within_12ms,r->isolated);
        else printf("null");
        printf("}");
    }
    printf("\n  }");
    printf(",\n  \"threshold_comparison\":");
    if(!ok)printf("null");
    else {
        printf("[");
        for(unsigned j=0;j<SENS_COUNT;j++){
            printf("%s\n    {\"floor_lsb\":%u,\"median_ratio\":%u",
                   j?",":"",sens_rules[j].floor,sens_rules[j].ratio);
            for(unsigned mode=0;mode<2;mode++){
                printf(",\"%s\":{",mode?"shifted_control":"real");
                for(unsigned k=0;k<2;k++){
                    struct sens_stat *r=mode?&sensitivity.control[k][j]:&sensitivity.real[k][j];
                    printf("%s\"%s\":{\"eligible\":%u,\"strong\":%u,\"within_12ms\":%u",
                        k?",":"",k?"press":"release",r->eligible,r->strong,r->within);
                    if(r->strong)printf(",\"residual_min_ns\":%"PRId64",\"residual_max_ns\":%"PRId64,r->lo,r->hi);
                    else printf(",\"residual_min_ns\":null,\"residual_max_ns\":null");
                    printf("}");
                }
                printf("}");
            }
            printf("}");
        }
        printf("\n  ]");
    }
    free(p.cal);
    printf(",\n  \"physical_clock_calibrated\":false,\n  \"live_ready\":false\n}\n");
    alarm(0);
    return ok?0:(p.interrupted?130:1);
}
#endif
