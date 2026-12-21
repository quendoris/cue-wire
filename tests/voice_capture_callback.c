/* Exercise production process_input with PipeWire's real buffer types.
 * The graph snapshot, queue and worker echo are synthetic. No device I/O. */
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <pipewire/pipewire.h>

static struct pw_time sample;
static unsigned queued;
static int sample_status;
static int snapshot(struct pw_stream *stream,struct pw_time *time,size_t size){
    (void)stream;
    assert(size==sizeof(*time));
    *time=sample;
    return sample_status;
}
static int queue_capture(struct pw_stream *stream,struct pw_buffer *b){
    (void)stream;
    assert(b->size==b->buffer->datas[0].chunk->size/2);
    queued++;
    return 0;
}
#define pw_stream_get_time_n snapshot
#define pw_stream_queue_buffer queue_capture
#define pw_main_loop_quit(loop) ((void)(loop))
#define main cuewire_bridge_main
#include "../tools/voice_m91_pw_deadline_bridge.c"
#undef main

static ssize_t echo_pcm(void *ctx,const uint8_t *packet,size_t bytes){
    struct session *s=ctx;
    assert(bytes>=16 && !memcmp(packet,"CWP1",4));
    uint32_t n=0;uint64_t frame=0;
    for(unsigned j=0;j<4;j++)n|=(uint32_t)packet[4+j]<<(8*j);
    for(unsigned j=0;j<8;j++)frame|=(uint64_t)packet[8+j]<<(8*j);
    assert(frame==s->ring.in && bytes==16+2*n);
    assert(deadline_return(&s->ring,&s->raw,&s->deadline,packet+16,n));
    return (ssize_t)bytes;
}
static void setup(struct session *s){
    *s=(struct session){.armed=true,.foreground=true,.acoustic=true,.pcm_fd=-1};
    s->link.context=s;s->link.post=echo_pcm;
    s->input.s=s;s->input.format_ok=true;
    queued=0;sample_status=0;
}
static uint8_t pattern(uint64_t i){return (uint8_t)(i*31u+i/1021u*17u);}

static void replay(uint32_t blocks,uint32_t large,uint64_t expected){
    struct session s;
    setup(&s);
    uint8_t pcm[2048],out[2048];
    struct spa_chunk chunk={.stride=2};
    struct spa_data d={.maxsize=sizeof(pcm),.data=pcm,.chunk=&chunk};
    struct spa_buffer buf={.n_datas=1,.datas=&d};
    struct pw_buffer b={.buffer=&buf};
    uint64_t frames=0;
    for(uint32_t i=0;i<blocks;i++){
        uint32_t n=i<large?1024:256;
        for(uint32_t j=0;j<2*n;j++)pcm[j]=pattern(2*frames+j);
        chunk.size=2*n;
        sample=(struct pw_time){.now=1000000+(int64_t)frames*20000,
            .rate={1,48000},.ticks=frames,.size=n};
        b.time=sample.now;
        /* Stale snapshot, query error, then a step and a repeated tick.
         * Finish with clean blocks so the injected audio is published. */
        if(i==blocks-64){b.time-=5000000;sample.size=1024;}
        sample_status=i==blocks-55?-EIO:0;
        if(i==blocks-32)sample.ticks+=n;
        process_input(&s.input,&b);
        frames+=n;
        assert(!s.stopping && queued==i+1 && s.raw.in==frames);
        assert(s.sent==frames && s.link.submitted==frames && s.ring.in==frames);
        enum bridge_result r=active_render(&s.ring,&s.raw,&s.deadline,&s.active_stats,out,n);
        if(frames<=M92_RAW_LEAD){assert(r==BRIDGE_START);continue;}
        assert(r==BRIDGE_PCM && s.raw.out==frames-M92_RAW_LEAD);
        for(uint32_t j=0;j<2*n;j++)assert(out[j]==pattern(2*(s.raw.out-n)+j));
    }
    assert(frames==expected && s.input_blocks==blocks && s.clock_faults==0);
    assert(!s.link.resets && !s.deadline.dry_frames && s.clock.warnings==4);
    assert(s.clock.time_skew==1 && s.clock.size_skew==1 && s.clock.query_errors==1);
    assert(s.clock.step_changes==1 && s.clock.repeated==1);
    printf("capture callback PASS %"PRIu64" frames, %u blocks\n",frames,blocks);
}

static void reject_bad_input(void){
    struct session s;
    uint8_t pcm[512]={0};
    struct spa_chunk chunk={.size=sizeof(pcm),.stride=2};
    struct spa_data d={.maxsize=sizeof(pcm),.data=pcm,.chunk=&chunk};
    struct spa_meta_header h={0};
    struct spa_meta meta={.type=SPA_META_Header,.size=sizeof(h),.data=&h};
    struct spa_buffer buf={.n_datas=1,.datas=&d,.n_metas=1,.metas=&meta};
    struct pw_buffer b={.buffer=&buf,.time=1};
    sample=(struct pw_time){.now=2,.rate={1,48000},.size=256};
    setup(&s);s.acoustic=false;
    process_input(&s.input,&b);
    assert(s.stopping && s.clock_faults==1 && !s.sent && !queued);
    setup(&s);h.flags=SPA_META_HEADER_FLAG_DISCONT;
    process_input(&s.input,&b);
    assert(s.flagged_input==1 && !s.sent && !queued && !s.clock.warnings);
    setup(&s);h.flags=0;chunk.flags=SPA_CHUNK_FLAG_CORRUPTED;
    process_input(&s.input,&b);
    assert(s.flagged_input==1 && !s.sent && !queued && !s.clock.warnings);
    setup(&s);chunk.flags=0;chunk.size--;
    process_input(&s.input,&b);
    assert(s.stopping && !s.sent && !queued && !s.clock.warnings);
    setup(&s);chunk.size++;s.input.format_ok=false;
    process_input(&s.input,&b);
    assert(s.stopping && !s.sent && !queued);
    setup(&s);s.sent=s.raw.in=BRIDGE_CAP;
    process_input(&s.input,&b);
    assert(s.stopping && s.sent==BRIDGE_CAP && s.clock.warnings==1 && !queued);
}

int main(void){
    reject_bad_input();
    /* Synthetic order and timestamps. Only lengths and block counts
     * correspond to the three field reports. */
    replay(293383,289211,297220096);
    replay(104405,0,26727680);
    replay(304406,0,77927936);
    return 0;
}
