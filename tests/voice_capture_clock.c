#include "../tools/cuewire_capture_clock.h"
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>

static struct capture_observation snapshot(uint64_t tick,uint32_t n){
    return (struct capture_observation){
        .num=1,.denom=48000,.frames=n,.size=n,.ticks=tick,
        .now=1000000,.buffer_time=1000000
    };
}

/* Every old rejection must still fail dry validation. In live mode the
 * next valid pair must compare cleanly even after a stale observation. */
static struct capture_clock inject(struct capture_observation bad,bool matched){
    struct capture_clock c={0};
    assert(!capture_clock_observe(&c,true,0,snapshot(1024,1024)));
    struct capture_clock strict=c;
    const char *fault=capture_clock_observe(&strict,false,1024,bad);
    assert(fault && strict.warnings==0);
    assert(!capture_clock_observe(&c,true,1024,bad));
    assert(!strcmp(fault,c.last_issue) && c.warnings==1 && c.anchored==matched);
    assert(c.last_frame==1024 && c.last_prev_tick==1024 && c.last_prev_frames==1024);
    assert(c.last.status==bad.status && c.last.ticks==bad.ticks);
    uint64_t next=matched?bad.ticks+bad.frames:17000;
    assert(!capture_clock_observe(&c,true,1280,snapshot(next,256)));
    assert(!capture_clock_observe(&c,true,1536,snapshot(next+256,1024)));
    assert(c.warnings==1 && c.anchored && c.last_frame==1024);
    return c;
}

int main(void){
    struct capture_clock c={0};
    assert(!capture_clock_observe(&c,false,0,snapshot(0,1024)));
    assert(!capture_clock_observe(&c,false,1024,snapshot(1024,256)));
    assert(!capture_clock_observe(&c,false,1280,snapshot(1280,1024)));
    assert(!c.last_issue && !c.warnings);
    struct capture_observation o=snapshot(2048,256);
    o.status=-EIO;
    assert(inject(o,false).query_errors==1);
    o.status=0;o.num=2;
    assert(inject(o,false).rate_mismatches==1);
    o.num=1;o.denom=44100;
    assert(inject(o,false).rate_mismatches==1);
    o.denom=48000;o.now=-1;
    assert(inject(o,false).invalid_time==1);
    o.now=1000000;o.buffer_time++;
    assert(inject(o,false).time_skew==1);
    o.buffer_time-=2;o.size=1024;
    c=inject(o,false);
    assert(c.time_skew==1 && c.size_skew==1 && c.warnings==1);
    o.buffer_time++;
    assert(inject(o,false).size_skew==1);
    assert(inject(snapshot(1024,256),true).repeated==1);
    assert(inject(snapshot(0,256),true).backwards==1);
    assert(inject(snapshot(1280,256),true).step_changes==1);
    assert(inject(snapshot(4096,256),true).step_changes==1);
    /* A burst of lagged buffers must not be compared to each other. */
    c=(struct capture_clock){0};
    o=snapshot(500,256);o.buffer_time=0;
    for(unsigned i=0;i<500;i++)
        assert(!capture_clock_observe(&c,true,i*256,o));
    assert(c.time_skew==500 && c.repeated==0 && !c.anchored);
    assert(!capture_clock_observe(&c,true,500*256,snapshot(500,256)));
    assert(c.anchored && c.warnings==500 && !c.last_prev_frames);
    puts("capture clock PASS");
    return 0;
}
