#ifndef CUEWIRE_DSP_H
#define CUEWIRE_DSP_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define CW_TILE 256u
struct cw_dsp;
struct cw_dsp_stats {
    uint64_t received, emitted, onsets, active_tiles, weighted, changed, peaks;
};
typedef bool (*cw_emit)(void *,uint64_t,const int16_t *,size_t);
struct cw_dsp *cw_dsp_create(void);
void cw_dsp_reset(struct cw_dsp *s);
void cw_dsp_destroy(struct cw_dsp *s);
struct cw_dsp_stats cw_dsp_stats(const struct cw_dsp *s);
/* Ordered 48 kHz mono PCM16. Emit finalized 256-frame tiles only.
 * A reset starts a new timeline. A live stop drops the unpublished tail. */
bool cw_dsp_feed(struct cw_dsp *s,const int16_t *pcm,size_t count,cw_emit emit,void *opaque);
#endif
