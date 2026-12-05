#ifndef CUEWIRE_M90_CYCLE_H
#define CUEWIRE_M90_CYCLE_H
#include <stdint.h>
#include <stdbool.h>
#include <limits.h>

struct cycle_range { uint64_t count; int64_t min,max; };
struct cycle_stats {
    uint64_t pairs, rejected, breaks, tick_mismatch, size_mismatch, backwards;
    uint64_t overflows, prev_tick, prev_buffer_time, prev_frames;
    int64_t prev_now;
    bool previous;
    struct cycle_range tick_minus_frames, buffer_step_scaled, graph_step_scaled;
    struct cycle_range graph_minus_buffer_ns, callback_minus_buffer_ns;
};
static void cycle_add(struct cycle_stats *s,struct cycle_range *r,__int128 v)
{
    if (v<INT64_MIN || v>INT64_MAX) { s->overflows++; return; }
    int64_t x=(int64_t)v;
    if (!r->count || x<r->min) r->min=x;
    if (!r->count || x>r->max) r->max=x;
    r->count++;
}
static void cycle_break(struct cycle_stats *s)
{
    s->previous=false;
    s->breaks++;
}
static void cycle_observe(struct cycle_stats *s,uint32_t frames,uint64_t tick,
        int64_t now,uint64_t buffer_time,int64_t callback,uint64_t size,
        uint32_t num,uint32_t denom)
{
    if (!frames || !buffer_time || buffer_time>INT64_MAX || now<0 ||
        callback<0 || num!=1 || denom!=48000) {
        s->rejected++;cycle_break(s);return;
    }
    s->pairs++;
    if (size!=frames) s->size_mismatch++;
    cycle_add(s,&s->graph_minus_buffer_ns,(__int128)now-buffer_time);
    cycle_add(s,&s->callback_minus_buffer_ns,(__int128)callback-buffer_time);
    if (s->previous) {
        if (tick<=s->prev_tick || now<=s->prev_now || buffer_time<=s->prev_buffer_time)
            s->backwards++;
        __int128 td=(__int128)tick-s->prev_tick-s->prev_frames;
        if (td) s->tick_mismatch++;
        cycle_add(s,&s->tick_minus_frames,td);
        cycle_add(s,&s->buffer_step_scaled,((__int128)buffer_time-s->prev_buffer_time)*48000-(__int128)s->prev_frames*1000000000);
        cycle_add(s,&s->graph_step_scaled,((__int128)now-s->prev_now)*48000-(__int128)s->prev_frames*1000000000);
    }
    s->prev_tick=tick;s->prev_frames=frames;s->prev_now=now;
    s->prev_buffer_time=buffer_time;s->previous=true;
}
#ifdef CUEWIRE_CYCLE_SELFTEST
#include <assert.h>
#include <stdio.h>
int main(void)
{
    struct cycle_stats s={0};
    cycle_observe(&s,480,100,1000000000,999000000,1000100000,480,1,48000);
    cycle_observe(&s,480,580,1010000000,1009000000,1010100000,480,1,48000);
    assert(s.pairs==2 && s.tick_mismatch==0 && s.tick_minus_frames.min==0);
    assert(s.buffer_step_scaled.min==0 && s.graph_step_scaled.max==0);
    assert(s.graph_minus_buffer_ns.min==1000000 && s.callback_minus_buffer_ns.max==1100000);
    cycle_observe(&s,480,1061,1020000001,1019000000,1020100000,479,1,48000);
    assert(s.tick_mismatch==1 && s.tick_minus_frames.max==1 && s.size_mismatch==1);
    assert(s.graph_step_scaled.max==48000);
    cycle_observe(&s,480,1061,1020000001,1019000000,1020100000,480,1,48000);
    assert(s.backwards==1);
    cycle_observe(&s,480,1541,1030000000,0,1030100000,480,1,48000);
    assert(s.rejected==1 && !s.previous);
    cycle_observe(&s,480,2021,1040000000,1039000000,1040100000,480,1,48000);
    assert(s.tick_minus_frames.count==3);
    cycle_break(&s);
    cycle_observe(&s,480,2501,1050000000,1049000000,1050100000,480,1,44100);
    assert(s.rejected==2 && s.breaks==3);
    cycle_add(&s,&s.graph_step_scaled,(__int128)INT64_MAX+1);
    assert(s.overflows==1 && s.graph_step_scaled.count==3);
    puts("M9.0b cycle arithmetic selftest: OK");
    return 0;
}
#endif
#endif
