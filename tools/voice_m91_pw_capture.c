/* M9.1a: finite framed PCM capture to a supervised anonymous pipe.
 * PCM is sent only to a foreground supervisor pipe; no files or event acquisition.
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

/* Startup exception is only for a separately built synthetic receiver.
 * No payload from a discarded buffer is forwarded or counted as PCM.
 */
#define STARTUP_EMPTY_LIMIT 8u
static bool can_skip_startup_empty(bool enabled, uint64_t accepted,
                                  uint64_t skipped, bool empty_only,
                                  bool bad_header)
{
    return enabled && accepted==0 && skipped<STARTUP_EMPTY_LIMIT &&
           empty_only && !bad_header;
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
    assert(can_skip_startup_empty(true,0,0,true,false));
    assert(can_skip_startup_empty(true,0,7,true,false));
    assert(!can_skip_startup_empty(true,0,8,true,false));
    assert(!can_skip_startup_empty(false,0,0,true,false));
    assert(!can_skip_startup_empty(true,1,0,true,false));
    assert(!can_skip_startup_empty(true,0,0,false,false));
    assert(!can_skip_startup_empty(true,0,0,true,true));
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
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/prctl.h>
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <spa/param/buffers.h>
#include <spa/buffer/meta.h>
#include "voice_m90_cycle.h"
#include "voice_m90_ingest.h"

struct probe {
    struct pw_main_loop *loop;
    struct pw_stream *stream;
    struct stats s;
    struct cycle_stats cycle;
    struct ingest_stats ingest;
    uint64_t sink_frames,sink_blocks,flagged_chunks;
    bool sink_fault;
    int pcm_fd;
    uint64_t pipe_faults, startup_empty_buffers, startup_empty_frames;
    uint32_t last_flagged_chunk_flags, last_flagged_header_flags;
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

static void send_block(void *data,uint64_t start,const uint8_t *pcm,uint32_t n)
{
    struct probe *p=data;
    if(p->sink_fault)return;
    if (!pcm || start!=p->sink_frames || !n || n>INGEST_BLOCK) {
        p->sink_fault=true;return;
    }
    uint8_t packet[16+2*INGEST_BLOCK]={'C','W','P','1'};
    for(unsigned j=0;j<4;j++)packet[4+j]=(uint8_t)(n>>(8*j));
    for(unsigned j=0;j<8;j++)packet[8+j]=(uint8_t)(start>>(8*j));
    memcpy(packet+16,pcm,2*n);
    size_t bytes=16+2*n;
    /* <= PIPE_BUF; nonblocking single write, never wait inside callback. */
    if(write(p->pcm_fd,packet,bytes)!=(ssize_t)bytes){
        p->pipe_faults++;p->sink_fault=true;return;
    }
    p->sink_frames+=n;p->sink_blocks++;
}

static void process(void *data)
{
    struct probe *p=data;
    struct stats *s=&p->s;
    if (p->stopping) return;
    s->callbacks++;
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
            struct spa_data *d=&buf->datas[0];
            bool bad_header=h && (h->flags&(SPA_META_HEADER_FLAG_DISCONT|SPA_META_HEADER_FLAG_CORRUPTED));
#ifdef CUEWIRE_TEST_SOURCE_RECEIVER
            const bool synthetic_receiver=true;
#else
            const bool synthetic_receiver=false;
#endif
            if (can_skip_startup_empty(synthetic_receiver,p->ingest.frames,
                    p->startup_empty_buffers,d->chunk->flags==SPA_CHUNK_FLAG_EMPTY,bad_header)) {
                p->startup_empty_buffers++;
                p->startup_empty_frames+=n;
                if(pw_stream_queue_buffer(p->stream,b)<0)stop(p,true);
                return;
            }
            bool valid=h && h->pts!=SPA_TIME_INVALID && h->pts>=0;
            pts_observe(s,n,h!=NULL,valid,h && (h->flags&SPA_META_HEADER_FLAG_DISCONT),
                        valid?h->pts:0,after);
            if (h && (h->flags&SPA_META_HEADER_FLAG_DISCONT)) cycle_break(&p->cycle);
            if (rc<0 || before<0 || after<before) cycle_break(&p->cycle);
            else cycle_observe(&p->cycle,n,t.ticks,t.now,b->time,after,t.size,t.rate.num,t.rate.denom);
            bool flagged=(d->chunk->flags&(SPA_CHUNK_FLAG_EMPTY|SPA_CHUNK_FLAG_CORRUPTED)) || bad_header;
            if (flagged) {
                p->flagged_chunks++;
                p->last_flagged_chunk_flags=d->chunk->flags;
                p->last_flagged_header_flags=h?h->flags:0;
                ingest_break(&p->ingest);
            }
            else {
                bool timing=rc>=0 && before>=0 && after>=before &&
                    t.rate.num==1 && t.rate.denom==48000 && t.now>0 &&
                    b->time==(uint64_t)t.now && t.size==n;
                ingest_clock(&p->ingest,p->ingest.frames,t.ticks,t.now,timing);
                if (!timing || p->ingest.epochs!=1 || p->ingest.clock_breaks) p->sink_fault=true;
                else if (!ingest_pcm(&p->ingest,d->data,d->maxsize,d->chunk->offset,
                                d->chunk->size,send_block,p)) ingest_break(&p->ingest);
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
    if (argc!=4 || !valid_target(argv[1])) {
        fprintf(stderr,"usage: %s alsa_input.NODE_NAME|OBJECT_SERIAL seconds(5..60) SUPERVISOR_PID\n",argv[0]);
        return 2;
    }
    char *end=NULL;
    long seconds=strtol(argv[2],&end,10);
    if (*end || seconds<5 || seconds>60) return 2;
    char *pid_end=NULL;
    long parent=strtol(argv[3],&pid_end,10);
    if(*pid_end || parent<=1 || parent!=getppid() ||
       prctl(PR_SET_PDEATHSIG,SIGKILL)<0 || parent!=getppid())return 2;
    struct stat st;
    if(fstat(STDOUT_FILENO,&st)<0 || !S_ISFIFO(st.st_mode) ||
       fpathconf(STDOUT_FILENO,_PC_PIPE_BUF)<16+2*INGEST_BLOCK)return 2;
    int pcm_fd=dup(STDOUT_FILENO);
    if(pcm_fd<0 || fcntl(pcm_fd,F_SETFD,FD_CLOEXEC)<0 ||
       fcntl(pcm_fd,F_SETFL,O_NONBLOCK)<0 ||
       dup2(STDERR_FILENO,STDOUT_FILENO)<0)return 2;
    signal(SIGPIPE,SIG_IGN);
    /* Independent process alarm: covers a stalled initialization/loop. */
    alarm((unsigned)seconds+5);
    pw_init(NULL,NULL);
    struct probe p={.pcm_fd=pcm_fd};
    p.loop=pw_main_loop_new(NULL);
    if (!p.loop) { pw_deinit(); return 2; }
    struct pw_loop *loop=pw_main_loop_get_loop(p.loop);
    struct spa_source *timer=pw_loop_add_timer(loop,on_timer,&p);
    if (!timer || !pw_loop_add_signal(loop,SIGINT,on_signal,&p) ||
        !pw_loop_add_signal(loop,SIGTERM,on_signal,&p)) { p.failed=true; goto cleanup; }
    struct timespec duration={.tv_sec=seconds};
    if (pw_loop_update_timer(loop,timer,&duration,NULL,false)<0) {
        p.failed=true; goto cleanup;
    }
    p.stream=pw_stream_new_simple(loop,"cuewire-m91-capture",
        pw_properties_new(PW_KEY_MEDIA_TYPE,"Audio",PW_KEY_MEDIA_CATEGORY,"Capture",
            PW_KEY_MEDIA_ROLE,"Communication",PW_KEY_NODE_NAME,"cuewire-m91-capture",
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
    if (p.stream) pw_stream_destroy(p.stream);
    pw_main_loop_destroy(p.loop);
    pw_deinit();
    close(p.pcm_fd);
    struct stats *s=&p.s;
    bool ok=!p.failed && p.timed_out && p.streaming && s->frames>0 &&
        s->frames==p.ingest.frames && p.ingest.frames==p.sink_frames && p.ingest.blocks==p.sink_blocks;
    printf("{\n  \"schema\":\"cuewire-M9.1a-pw-capture-v1\",\n  \"ok\":%s",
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
    printf(",\n  \"pipe_faults\":%"PRIu64,p.pipe_faults);
    printf(",\n  \"startup_empty_buffers\":%"PRIu64",\n  \"startup_empty_frames\":%"PRIu64,
           p.startup_empty_buffers,p.startup_empty_frames);
    printf(",\n  \"last_flagged_chunk_flags\":%u,\n  \"last_flagged_header_flags\":%u",
           p.last_flagged_chunk_flags,p.last_flagged_header_flags);
#ifdef CUEWIRE_TEST_SOURCE_RECEIVER
    printf(",\n  \"synthetic_receiver_build\":true");
#else
    printf(",\n  \"synthetic_receiver_build\":false");
#endif
    printf(",\n  \"physical_clock_calibrated\":false,\n  \"live_ready\":false\n}\n");
    alarm(0);
    return ok?0:(p.interrupted?130:1);
}
#endif
