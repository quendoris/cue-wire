"""Lightweight foreground transport constants, independent of NumPy/SciPy."""
import struct

HEADER=struct.Struct('<4sIQ')
READ_SIZE=4096
MAX_FRAMES=512
PIPE_CAP=8192
