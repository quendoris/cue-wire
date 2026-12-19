"""One local format list and one nonblocking Linux directory descriptor per TUI."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import struct

EXTENSIONS=frozenset((Path(__file__).resolve().parents[1]/"src/audio_extensions.txt")
                     .read_text(encoding="ascii").split())


def supported(path):
    p=Path(path)
    return (not p.name.startswith(".") and p.name.isprintable()
            and p.suffix.lower()[1:] in EXTENSIONS)


# No IN_CREATE/IN_MODIFY. A copy becomes a candidate on close, or when
# moved into the directory under its final name. File writes never wake
# us for every chunk. Directory loss never silently switches to polling.
CLOSE_WRITE=0x8
MOVED_FROM=0x40
MOVED_TO=0x80
DELETE=0x200
DELETE_SELF=0x400
MOVE_SELF=0x800
OVERFLOW=0x4000
IGNORED=0x8000
ONLYDIR=0x01000000
DONT_FOLLOW=0x02000000
ISDIR=0x40000000
HEADER=struct.Struct("iIII")


class DirectoryWatch:
    def __init__(self,folder):
        self.root=Path(folder).expanduser()
        if not self.root.is_absolute():
            raise ValueError("An absolute library directory is required")
        libc=ctypes.CDLL(None,use_errno=True)
        self.fd=libc.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
        if self.fd<0:
            code=ctypes.get_errno()
            raise OSError(code,os.strerror(code))
        try:
            flags=CLOSE_WRITE|MOVED_FROM|MOVED_TO|DELETE|DELETE_SELF|MOVE_SELF|ONLYDIR|DONT_FOLLOW
            self.wd=libc.inotify_add_watch(self.fd,os.fsencode(self.root),flags)
            if self.wd<0:
                code=ctypes.get_errno()
                raise OSError(code,os.strerror(code))
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.fd>=0:
            os.close(self.fd)
            self.fd=-1

    def read(self):
        """One bounded batch per wakeup. None requests overflow recovery."""
        try:
            data=os.read(self.fd,65536)
        except BlockingIOError:
            return set()
        offset=0
        changed=set()
        overflow=False
        while offset<len(data):
            wd,mask,_,size=HEADER.unpack_from(data,offset)
            offset+=HEADER.size
            name=os.fsdecode(data[offset:offset+size].split(b"\0",1)[0])
            offset+=size
            if mask&OVERFLOW:
                overflow=True
            elif wd!=self.wd or mask&(IGNORED|DELETE_SELF|MOVE_SELF):
                raise OSError("Library directory lost. Select the directory again.")
            elif name and not mask&ISDIR and supported(name):
                changed.add(self.root/name)
        return None if overflow else changed
