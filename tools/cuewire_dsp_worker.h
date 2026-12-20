#ifndef CUEWIRE_DSP_WORKER_H
#define CUEWIRE_DSP_WORKER_H
#include "cuewire_dsp.h"
#include <sys/types.h>

struct cw_worker;
struct cw_worker *cw_worker_start(void);
/* Only called by the bridge's main loop. Both operations are nonblocking. */
ssize_t cw_worker_post(void *worker,const uint8_t *packet,size_t bytes);
ssize_t cw_worker_read(struct cw_worker *worker,uint8_t *data,size_t limit);
/* Stop callbacks before joining. Partial unpublished work may be discarded. */
bool cw_worker_stop(struct cw_worker *worker,struct cw_dsp_stats *stats);
#endif
