#ifndef CUEWIRE_CAPTURE_CLOCK_H
#define CUEWIRE_CAPTURE_CLOCK_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* A queued capture buffer has its own timestamp. The driver's latest
 * pw_time snapshot can already describe another cycle when we dequeue it.
 * Compare ticks only between adjacent, matched 48 kHz observations. */
struct capture_observation {
    int status;
    uint32_t num,denom,frames;
    int64_t now;
    uint64_t buffer_time,size,ticks;
};
struct capture_clock {
    bool anchored;
    uint64_t tick;
    uint32_t frames;
    uint64_t warnings,query_errors,rate_mismatches,invalid_time,time_skew,size_skew;
    uint64_t repeated,backwards,step_changes;
    const char *last_issue;
    struct capture_observation last;
    uint64_t last_frame,last_prev_tick;
    uint32_t last_prev_frames; /* zero if there was no adjacent anchor */
};

/* Only the dry validation modes require proof of graph continuity.
 * Live PCM is independently validated, addressed by actual frame count
 * and bounded by the raw ring. Never seek the audio cursors to graph time. */
static const char *capture_clock_observe(struct capture_clock *c,bool live,
                                        uint64_t frame,struct capture_observation o)
{
    const char *issue=NULL;
    if(o.status<0){
        c->query_errors++;issue="capture clock query failed";
    }else{
        if(o.num!=1 || o.denom!=48000){
            c->rate_mismatches++;issue="capture clock rate mismatch";
        }
        if(o.now<=0){
            c->invalid_time++;issue="capture clock time unavailable";
        }else if(o.buffer_time!=(uint64_t)o.now){
            c->time_skew++;issue="capture buffer time mismatch";
        }
        if(o.size!=o.frames){
            c->size_skew++;issue="capture clock quantum mismatch";
        }
    }
    bool matched=!issue;
    if(matched && c->anchored){
        if(o.ticks==c->tick){
            c->repeated++;issue="capture clock tick repeated";
        }else if(o.ticks<c->tick){
            c->backwards++;issue="capture clock tick regressed";
        }else if(o.ticks-c->tick!=c->frames){
            c->step_changes++;issue="capture clock step mismatch";
        }
    }
    if(issue){
        c->last_issue=issue;c->last=o;c->last_frame=frame;
        c->last_prev_tick=c->anchored?c->tick:0;
        c->last_prev_frames=c->anchored?c->frames:0;
        if(!live)return issue;
        c->warnings++;
    }
    /* A coherent snapshot after a tick jump is itself the new anchor.
     * An unrelated snapshot breaks the chain until the next matched one. */
    c->anchored=matched;
    if(matched){c->tick=o.ticks;c->frames=o.frames;}
    return NULL;
}
#endif
