"""Pure centered even projection for display, not an audio effect."""
import numpy as np


def fold_pcm16(pcm):
    """Return twice the even part, center-out, in exact signed int32 LSB.

    Window center is halfway between samples N/2-1 and N/2.
    Divide by 2 for even-part amplitude or 65536 for normalized display.
    The odd part is not retained by this projection.
    """
    if (not isinstance(pcm, np.ndarray) or pcm.ndim != 1 or
            pcm.dtype.kind != 'i' or pcm.dtype.itemsize != 2 or
            len(pcm) < 2 or len(pcm) % 2):
        raise ValueError('expected nonempty even-length 1D PCM16 window')
    c = len(pcm)//2
    return pcm[c:].astype(np.int32) + pcm[:c][::-1].astype(np.int32)
