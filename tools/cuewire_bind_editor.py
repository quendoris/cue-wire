"""Foreground music-object browser: explicit reads and confirmed bindings."""
from __future__ import annotations
import json
import os
from pathlib import Path
import shlex
import select
import subprocess
import time
import stat
import struct
import cuewire_keymap as keys
import cuewire_audio as audio

SCHEMA="cuewire-binding-groups-v2"
PROFILE=keys.DIRECTORY/"cuewire-binding-groups-v2.json"
LIMIT=512
COLORS=((184,204,165),(166,193,220),(218,180,204),(221,199,153))
LAYOUTS=("List","Table","Tiles","Large")
MODES=("Name","Name reverse","Size","Date")
FILTERS=("All","Assigned","Unassigned")


CLIPBOARD_LIMIT=4096
CLIPBOARD_TIMEOUT=.4


def clipboard_directory(raw):
    """Decode a single absolute path, never shell-expand or execute it."""
    if len(raw)>CLIPBOARD_LIMIT:return None
    try:value=raw.decode("utf-8",errors="strict")
    except UnicodeError:return None
    # Accept one conventional line terminator, not multiple paths.
    if value.endswith("\r\n"):value=value[:-2]
    elif value.endswith("\n"):value=value[:-1]
    if not value or not value.isprintable() or not Path(value).is_absolute():
        return None
    return value


def read_clipboard_directory():
    """One explicit Wayland clipboard read; bounded time, bytes and lifetime."""
    deadline=time.monotonic()+CLIPBOARD_TIMEOUT
    data=bytearray()
    try:
        child=subprocess.Popen(
            ["wl-paste","--no-newline","--type","text/plain"],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    except OSError:return None
    try:
        fd=child.stdout.fileno()
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:return None
            ready,_,_=select.select([fd],[],[],remaining)
            if not ready:return None
            chunk=os.read(fd,CLIPBOARD_LIMIT+1-len(data))
            if not chunk:break
            data.extend(chunk)
            if len(data)>CLIPBOARD_LIMIT:return None
        if child.wait(timeout=max(0.,deadline-time.monotonic()))!=0:return None
        return clipboard_directory(bytes(data))
    except (OSError,subprocess.TimeoutExpired):return None
    finally:
        if child.poll() is None:
            try:child.kill()
            except ProcessLookupError:pass
        child.wait()
        child.stdout.close()


class ExistingProfile(ValueError):
    """An owned saved profile requires an explicit replacement."""


def keypad_present():
    """Read capabilities only, never open event devices. None = unknown."""
    seen=False
    try:
        for path in Path("/sys/class/input").glob("event*/device/capabilities/key"):
            try:
                words=path.read_text().split()
                if not words or len(words)>128:continue
                # Linux bitmap uses native unsigned long words, high first.
                bits=8*struct.calcsize("L")
                mask=0
                for word in words:
                    n=int(word,16)
                    if n>=1<<bits:raise ValueError("bad bitmap")
                    mask=(mask<<bits)|n
            except (OSError,ValueError):continue
            # Also accept a separate USB keypad without alphabet keys.
            if all(mask&(1<<k) for k in (82,79,80,81,75,76,77,71,72,73)):
                return True
            if all(mask&(1<<k) for k in (28,30,31,32,33)):
                seen=True
    except OSError:return None
    return False if seen else None


def options(command):
    args=shlex.split(command)
    if not args or args[0]!="binds":raise ValueError("Expected binds")
    folder=None;free=False;i=1
    while i<len(args):
        a=args[i];i+=1
        if a=="--free" and not free:free=True
        elif a in ("-d","--directory") and folder is None and i<len(args):
            folder=args[i];i+=1
        else:raise ValueError("binds [-d DIRECTORY] [--free]")
    return folder,free


def chord(value,free):
    c=keys.parse_key(value)
    if c.endswith(" x2"):raise ValueError("Use two successive keys instead of x2")
    if c in ("CTRL + C","CTRL + D"):raise ValueError("Terminal exit chord is protected")
    if not free and c not in keys.KEYS:raise ValueError("NumPad only; use binds --free for other chords")
    return c


def sequence(value,free,stop=False):
    seq=tuple(chord(v.strip(),free) for v in value.split(","))
    if len(seq) not in ((1,) if stop else (1,2)):raise ValueError("Use one or two chords; stop needs one")
    return seq


def overlaps(a,b):
    return a==b or (a.split(" + ")[-1]==b.split(" + ")[-1] and (a in keys.KEYS or b in keys.KEYS))


def validate(groups,stop,free):
    if not isinstance(free,bool) or not isinstance(groups,list) or len(groups)>100:
        raise ValueError("Invalid group profile")
    stop=sequence(stop,free,True)[0]
    seen=[];files=set();out=[]
    for g in groups:
        if not isinstance(g,dict) or set(g)!={"gesture","tracks"}:raise ValueError("Invalid group")
        if not isinstance(g["gesture"],list) or len(g["gesture"]) not in (1,2) or not all(isinstance(v,str) for v in g["gesture"]):
            raise ValueError("Invalid gesture")
        seq=sequence(",".join(g["gesture"]),free)
        if any(overlaps(stop,c) for c in seq):raise ValueError("Gesture conflicts with immediate stop")
        if any(len(seq)==len(p) and all(overlaps(x,y) for x,y in zip(seq,p)) for p in seen):
            raise ValueError("Gesture conflicts with an existing gesture")
        tracks=g["tracks"]
        if not isinstance(tracks,list) or not 1<=len(tracks)<=LIMIT:raise ValueError("Invalid track group")
        for p in tracks:
            if not isinstance(p,str) or not Path(p).is_absolute() or not audio.supported(p) or p in files:
                raise ValueError("Invalid or multiply assigned audio path")
            files.add(p)
        seen.append(seq);out.append({"gesture":list(seq),"tracks":list(tracks)})
    if len(files)>LIMIT:raise ValueError("Too many assigned tracks")
    return out,stop


def save(groups,stop,free):
    groups,stop=validate(groups,stop,free)
    data=json.dumps(dict(schema=SCHEMA,groups=groups,stop=stop,free=free),ensure_ascii=True,indent=2)+"\n"
    if len(data)>256*1024:raise ValueError("Draft too large")
    keys.private_directory()
    keys.atomic_private(PROFILE,data)


def load():
    keys.private_directory()
    m=PROFILE.lstat()
    if not stat.S_ISREG(m.st_mode) or m.st_uid!=os.getuid() or m.st_mode&0o777!=0o600 or m.st_size>256*1024:
        raise ValueError("Unsafe draft profile")
    d=json.loads(PROFILE.read_text(encoding="utf-8"))
    if not isinstance(d,dict) or set(d)!={"schema","groups","stop","free"} or d["schema"]!=SCHEMA:
        raise ValueError("Invalid draft schema")
    g,s=validate(d["groups"],d["stop"],d["free"])
    return g,s,d["free"]


class Editor:
    def __init__(self,folder=None,free=False,*,allow_io=True):
        self.allow_io=allow_io;self.loaded=False
        self.activate=None
        self.on_folder=None
        self.active_groups=[]
        self.replace_pending=False
        self.folder=None;self.dirs=[];self.files=[];self.meta={}
        self.keypad_present=keypad_present() if allow_io else None
        free=free or self.keypad_present is False
        self.groups=[];self.stop="KP_Decimal";self.free=free
        self.selected=set();self.search="";self.layout=0;self.sort=0;self.filter=0
        self.offset=0;self.tree_offset=0;self.cursor=0;self.targets=[]
        self.field=None;self.text="";self.text_tail=0;self.pending=[];self.binding=False
        self.message="Choose Directory or use binds -d PATH. No automatic scan."
        self.dirty=False
        if folder is not None:self.open(folder)

    def open(self,folder):
        if not self.allow_io:raise ValueError("Demo: filesystem access disabled")
        p=Path(folder).expanduser()
        if not p.is_absolute():raise ValueError("Use an absolute directory")
        if p.is_symlink() or not p.is_dir():raise ValueError("Choose an existing non-symlink directory")
        dirs=[];files=[];meta={}
        with os.scandir(p) as it:
            for i,e in enumerate(it,1):
                if i>LIMIT:raise ValueError("Directory exceeds 512 entries")
                if e.is_dir(follow_symlinks=False):dirs.append(Path(e.path))
                elif audio.supported(e.name) and e.is_file(follow_symlinks=False):
                    f=Path(e.path);st=e.stat(follow_symlinks=False)
                    files.append(f);meta[f]=(st.st_size,st.st_mtime_ns)
        if self.on_folder is not None:self.on_folder(str(p))
        self.folder=p;self.dirs=sorted(dirs,key=lambda x:x.name.casefold())
        self.files=files;self.meta=meta;self.selected.clear()
        self.offset=self.tree_offset=self.cursor=0
        self.binding=False;self.pending=[];self.search="";self.field=None;self.text=""
        self.message=f"{len(files)} audio files · no playback"

    def items(self):
        order=sorted(self.files,key=lambda p:(p.name.casefold(),p.name))
        if self.sort==1:order.reverse()
        elif self.sort in (2,3):order.sort(key=lambda p:self.meta[p][self.sort-2],reverse=True)
        groups={Path(p):i for i,g in enumerate(self.groups) for p in g["tracks"]}
        out=[];used=set()
        query=(self.text if self.field=="search" else self.search).casefold()
        for p in order:
            i=groups.get(p)
            if self.filter==1 and i is None:continue
            if self.filter==2 and i is not None:continue
            tracks=(p,) if i is None else tuple(Path(v) for v in self.groups[i]["tracks"])
            if not any(query in q.name.casefold() for q in tracks):continue
            if i is None:out.append((tracks,None))
            elif i not in used:
                used.add(i);out.append((tracks,i))
        return out

    def select(self,tracks):
        tracks=set(tracks)
        if tracks<=self.selected:self.selected-=tracks
        else:self.selected|=tracks
        self.pending=[];self.binding=bool(self.selected)
        self.message=("Selected: NumPad / F1-F12 / Chord, then Enter" if self.free else "Selected: press 1-2 keys, then Enter") if self.binding else "Playback mode"

    def captured(self,ch):
        if not self.binding or not self.selected:return
        c=chord(ch,self.free)
        if c==self.stop:raise ValueError("Stop is protected")
        if len(self.pending)>=2:raise ValueError("Press Enter to confirm, or Esc to cancel")
        self.pending.append(c)
        self.message="Enter confirms / Esc cancels"

    def assign(self,seq):
        if not self.selected:raise ValueError("Select at least one track")
        selected={str(p) for p in self.selected}
        remaining=[]
        for g in self.groups:
            old=set(g["tracks"])
            if old & selected and not old<=selected:raise ValueError("Select whole existing group before replacing")
            if not old<=selected:remaining.append(g)
        remaining.append({"gesture":list(seq),"tracks":sorted(selected)})
        groups,stop=validate(remaining,self.stop,self.free)
        self.commit(groups,stop)
        self.selected.clear();self.binding=False;self.pending=[]

    def commit(self,groups,stop):
        if self.activate is not None:
            self.activate(groups,stop)
            self.active_groups=list(groups)
        self.groups,self.stop=groups,stop
        self.replace_pending=False
        self.dirty=True
        self.message="Active / unsaved" if self.activate is not None else "Draft staged; not active"
        if self.activate is not None and self.allow_io:
            try:
                self.persist()
            except ExistingProfile as exc:
                self.replace_pending=True
                self.message="Active, not saved: "+str(exc)
            except (OSError,ValueError,RuntimeError) as exc:
                self.message="Active, not saved: "+str(exc)[:100]

    def persist(self,replace=False):
        if not self.allow_io:raise ValueError("Demo: no profile writes")
        if not replace and not self.loaded and (PROFILE.exists() or PROFILE.is_symlink()):
            # Check safety before offering a replacement action.
            m=PROFILE.lstat()
            if not stat.S_ISREG(m.st_mode) or m.st_uid!=os.getuid() or m.st_mode&0o777!=0o600:
                raise ValueError("Unsafe existing profile")
            raise ExistingProfile("Existing profile: click Replace saved to confirm")
        # Never replace an unsafe path even on explicit replace.
        if PROFILE.exists() or PROFILE.is_symlink():
            m=PROFILE.lstat()
            if not stat.S_ISREG(m.st_mode) or m.st_uid!=os.getuid() or m.st_mode&0o777!=0o600:
                raise ValueError("Unsafe existing profile")
        save(self.groups,self.stop,self.free)
        self.loaded=True;self.dirty=False;self.replace_pending=False
        self.message="Active / saved" if self.groups==self.active_groups else "Draft saved; not active"

    def confirm(self):
        if not self.pending:raise ValueError("Press a key before Enter")
        self.assign(tuple(self.pending))

    def click_directory(self):
        # Keyboard 'd' remains manual; a left click explicitly requests paste.
        self.action("directory")
        if not self.allow_io:return
        value=read_clipboard_directory()
        if value is not None:
            self.text=value
            self.message="Clipboard path inserted; Enter opens / Esc cancels"
        else:
            self.message="No absolute text path in clipboard; edit manually"

    def action(self,name):
        if name in ("directory","search","chord","stop"):self.text_tail=0
        if name=="directory":self.field="directory";self.text=str(self.folder or "")
        elif name=="search":
            self.field="search";self.text=self.search
            self.message="Type to filter; Enter confirms / Esc restores / Ctrl+U clears"
        elif name=="free":
            new=not self.free
            validate(self.groups,self.stop,new)
            self.free=new;self.dirty=True;self.pending=[]
        elif name=="filter":
            self.filter=(self.filter+1)%len(FILTERS)
            self.offset=self.cursor=0
            self.action("clear")
        elif name=="layout":
            self.layout=(self.layout+1)%len(LAYOUTS);self.offset=self.cursor=0
            self.message="Layout: "+LAYOUTS[self.layout]
        elif name=="sort":
            self.sort=(self.sort+1)%len(MODES);self.offset=self.cursor=0
            self.message="Sort: "+MODES[self.sort]
        elif name=="assign":
            if not self.selected:raise ValueError("Select tracks first")
            self.binding=True;self.pending=[]
            self.message="Press 1-2 keys, then Enter"
        elif name=="chord":
            if not self.free:raise ValueError("Use binds --free for expanded chords")
            self.field="gesture";self.text=""
        elif name=="stop":self.field="stop";self.text=self.stop
        elif name in ("save","save-replace"):
            try:self.persist(replace=name=="save-replace")
            except ExistingProfile:
                self.replace_pending=True
                self.message="Existing profile: Replace saved explicitly, or keep it unchanged"
        elif name=="load":
            if not self.allow_io:raise ValueError("Demo: no profile reads")
            if self.dirty:raise ValueError("Save or discard changes first")
            g,s,f=load()
            prior_free=self.free
            self.free=f or self.free
            try:
                if self.activate is not None:self.activate(g,s)
            except Exception:
                self.free=prior_free
                raise
            self.groups,self.stop=g,s;self.loaded=True;self.replace_pending=False
            self.active_groups=list(g) if self.activate is not None else []
            self.selected.clear();self.binding=False;self.pending=[]
            self.message="Saved bindings restored" if self.activate is not None else "Draft loaded; not active"
        elif name=="unbind":
            selected={str(p) for p in self.selected}
            new=[g for g in self.groups if not set(g["tracks"])<=selected]
            if new!=self.groups:self.commit(new,self.stop)
            self.selected.clear();self.binding=False;self.pending=[]
        elif name=="apply":self.commit(self.groups,self.stop)
        elif name=="clear":self.selected.clear();self.binding=False;self.pending=[]

    def keypad(self,n):
        if not self.binding:raise ValueError("Select tracks first")
        self.captured("KP_"+n)

    def mouse_target(self,x,y):
        return next(((kind,value) for rect,kind,value in reversed(self.targets)
                     if rect.contains(x,y)),None)

    def finish_search(self):
        self.search=self.text
        self.field=None;self.text=""
        self.action("clear")
        self.message="Search: "+(self.search or "(all tracks)")

    def cancel_field(self):
        self.field=None;self.text=""
        self.offset=self.cursor=0
        self.message="Edit cancelled"

    def handle_mouse(self,key):
        _,button,x,y=key.split(":");x=int(x);y=int(y);button=int(button)
        if button in (64,65):
            if x<getattr(self,"tree_right",0):self.tree_offset=max(0,self.tree_offset+(-1 if button==64 else 1))
            else:self.offset=max(0,self.offset+(-2 if button==64 else 2))
            return
        if button!=0:return
        target=self.mouse_target(x,y)
        if target is None:return
        kind,value=target
        if self.field:
            if kind=="action" and value==self.field:return
            # Search is a transient filter; clicking a result/control accepts
            # that visible filter. Other unconfirmed edits are discarded.
            if self.field=="search":self.finish_search()
            else:self.cancel_field()
        if kind=="action":
            if value=="directory":self.click_directory()
            else:self.action(value)
        elif kind=="dir":self.open(str(value))
        elif kind=="track":self.select(value)
        elif kind=="key":self.keypad(value)

    def handle(self,key):
        """True leaves the editor tab; only terminal-local input is consumed."""
        try:
            # Mouse navigation must not be swallowed by an open text field.
            if key.startswith("MOUSE:"):
                self.handle_mouse(key)
                return False
            if self.field:
                if key=="ESC":self.cancel_field();return False
                before=self.text
                pos=len(self.text)-min(len(self.text),self.text_tail)
                if key=="LEFT":self.text_tail=min(len(self.text),self.text_tail+1)
                elif key=="RIGHT":self.text_tail=max(0,self.text_tail-1)
                elif key=="BACKSPACE":
                    if pos:self.text=self.text[:pos-1]+self.text[pos:]
                elif key=="DELETE":
                    if pos<len(self.text):
                        self.text=self.text[:pos]+self.text[pos+1:]
                        self.text_tail=max(0,self.text_tail-1)
                elif key=="CTRL_U":self.text="";self.text_tail=0
                elif key=="ENTER":
                    field=self.field;value=self.text
                    if field=="directory":self.open(value)
                    elif field=="search":self.finish_search()
                    elif field=="gesture":
                        self.pending=list(sequence(value,self.free));self.message="Enter confirms"
                    elif field=="stop":
                        groups,stop=validate(self.groups,value,self.free);self.commit(groups,stop)
                    self.field=None;self.text=""
                elif len(key)==1 and key.isprintable() and len(self.text)<4096:
                    self.text=self.text[:pos]+key+self.text[pos:]
                if self.field=="search" and self.text!=before:self.offset=self.cursor=0
                return False
            if key=="ESC":
                if self.binding:self.selected.clear();self.binding=False;self.pending=[];return False
                if self.dirty:
                    self.message="Unsaved changes. Save or press q to leave without saving."
                    return False
                return True
            if key=="q":return True
            if key=="DELETE":self.action("unbind");return False
            if self.binding and self.free and key in tuple(f"F{i}" for i in range(1,13)):
                self.captured(key);return False
            if self.binding and len(key)==1 and key in "0123456789":
                self.message="Use physical registered NumPad"
                return False
            if key in ("UP","DOWN","LEFT","RIGHT"):
                items=self.items()
                cols=getattr(self,"cols",2)
                step={"UP":-cols,"DOWN":cols,"LEFT":-1,"RIGHT":1}[key]
                self.cursor=max(0,min(max(0,len(items)-1),self.cursor+step))
                self.offset=min(self.offset,self.cursor)
                if self.cursor>=self.offset+getattr(self,"capacity",2):self.offset=self.cursor-getattr(self,"capacity",2)+1
            elif key=="ENTER" and self.binding:self.confirm()
            elif key==" " and self.items():self.select(self.items()[self.cursor][0])
            elif key in ("a","s","d","/","f"):
                self.action({"a":"assign","s":"save","d":"directory","/":"search","f":"filter"}[key])
        except (OSError,ValueError,RuntimeError) as e:self.message=str(e)[:160]
        return False


def paint(e,canvas):
    import cuewire_tui as ui
    from cuewire_workspace import display
    w,h=canvas.width,canvas.height
    e.targets=[];e.tree_right=0
    if w<64 or h<13:
        canvas.write(2,2,"Binding browser needs 64x13 content area; collapse command dock",ui.WARN);return
    bg=(26,43,47)
    for y in range(1,h-1):
        for x in range(1,w-1):canvas.cell(x,y," ",bg=bg)
    canvas.rect(ui.Rect(1,1,w-2,h-2),True,fill_alpha=1.)
    canvas.write(3,1," BINDINGS / MUSIC OBJECTS ",ui.SITE_ACCENT,True)
    canvas.write(max(3,w-22),1,"ASSIGN" if e.binding else "PLAYBACK",ui.SITE_ACCENT,True)
    def target(x,y,ww,hh,label,kind,value,color=ui.MUTED,fill=False):
        ww=min(ww,w-1-x);hh=min(hh,h-1-y)
        if x<1 or y<1 or ww<=0 or hh<=0:return
        rect=ui.Rect(x,y,ww,hh)
        if fill:
            for yy in range(y,y+hh):
                for xx in range(x,x+ww):canvas.cell(xx,yy," ",bg=ui.blend(bg,color,.19))
        canvas.write(x,y,display(label),color,True,maxlen=ww)
        e.targets.append((rect,kind,value))
    compact=h<19
    toolbar_y=2 if compact else 3
    directory_y=3 if compact else 5
    heading_y=4 if compact else 7
    start_y=heading_y+1
    x=3
    for label,a in (("["+LAYOUTS[e.layout]+"]","layout"),("[Sort: "+MODES[e.sort]+"]","sort"),("[Search]","search"),("["+FILTERS[e.filter]+"]","filter")):
        target(x,toolbar_y,len(label),1,label,"action",a);x+=len(label)+2
    target(3,directory_y,w-6,1,"Directory: "+str(e.folder or "(choose path)"),"action","directory",ui.TEXT)
    left=max(18,min(32,w//4));e.tree_right=left+4
    canvas.write(3,heading_y,"FOLDERS",ui.SITE_ACCENT,True)
    query=e.text if e.field=="search" else e.search
    canvas.write(left+5,heading_y,"TRACKS / "+str(len(e.selected))+" selected"+(" / search: "+display(query) if query else ""),ui.SITE_ACCENT,True,maxlen=w-left-8)
    bottom=h-4;rows=max(1,bottom-start_y)
    dirs=([e.folder.parent] if e.folder is not None and e.folder.parent!=e.folder else [])+e.dirs
    e.tree_offset=min(e.tree_offset,max(0,len(dirs)-rows))
    for i,p in enumerate(dirs[e.tree_offset:e.tree_offset+rows]):
        target(3,start_y+i,left,1,(".. / " if p==getattr(e.folder,"parent",None) else "|- ")+p.name,"dir",p)
    items=e.items()
    if not items:
        canvas.write(left+5,start_y,"No matching tracks" if query or e.filter else "No audio tracks",ui.MUTED,maxlen=w-left-8)
    cols=1 if e.layout==1 else 2 if e.layout in (0,3) else 3
    stride=1 if e.layout in (0,1) else 2 if e.layout==2 else 3
    stride=min(stride,rows)
    e.cols=cols
    cw=max(1,(w-left-8)//cols);capacity=max(1,rows//stride)*cols;e.capacity=capacity
    e.offset=min(e.offset,max(0,len(items)-capacity));e.cursor=min(e.cursor,max(0,len(items)-1))
    for j,(tracks,i) in enumerate(items[e.offset:e.offset+capacity]):
        xx=left+5+(j%cols)*cw;yy=start_y+(j//cols)*stride
        selected=set(tracks)<=e.selected
        label=("> " if j+e.offset==e.cursor else "  ")+("[x] " if selected else "[ ] ")+tracks[0].name
        if i is not None:label+=" +"+str(len(tracks)-1) if len(tracks)>1 else ""
        suffix=(" / "+",".join(v.replace("KP_","") for v in e.groups[i]["gesture"])) if i is not None else ""
        if i is not None and e.groups[i] not in e.active_groups:suffix+=" *"
        color=COLORS[i%len(COLORS)] if i is not None else ui.TEXT
        target(xx,yy,cw-1,stride,label[:max(0,cw-2-len(suffix))]+suffix,"track",tracks,color,selected or i is not None)
        if stride>1 and len(tracks)>1:canvas.write(xx,yy+1,f"Random group: {len(tracks)} tracks",color,maxlen=cw-1)
        elif e.layout==1 and i is None:canvas.write(w-18,yy,str(e.meta.get(tracks[0],(0,0))[0])+" B",ui.MUTED,maxlen=15)
    x=3
    target(x,h-4,6,1,"[free]","action","free",(105,162,244) if e.free else ui.MUTED,e.free);x+=8
    if e.binding:
        if any(set(g["tracks"])<={str(p) for p in e.selected} for g in e.groups):
            target(x,h-4,8,1,"[Unbind]","action","unbind",ui.MUTED);x+=10
        if e.free:target(x,h-4,7,1,"[Chord]","action","chord",ui.SITE_ACCENT);x+=9
    elif e.dirty:
        label,action=("[Replace saved]","save-replace") if e.replace_pending else ("[Save]","save")
        target(x,h-4,len(label),1,label,"action",action,ui.SITE_ACCENT);x+=len(label)+2
    else:
        target(x,h-4,6,1,"[Load]","action","load",ui.MUTED);x+=8
    stop_label="Stop: "+e.stop
    target(x,h-4,len(stop_label),1,stop_label,"action","stop",ui.MUTED)
    canvas.write(3,h-3,display(e.message),ui.MUTED,maxlen=w-6)
    if e.field:
        prefix=e.field+": "
        value=display(prefix+e.text)
        pos=len(prefix)+len(e.text)-min(len(e.text),e.text_tail)
        length=w-6
        start=max(0,pos-length+1)
        canvas.write(3,h-2," "*length,ui.SITE_ACCENT)
        canvas.write(3,h-2,value[start:start+length],ui.SITE_ACCENT)
        canvas.mark_cursor(3+pos-start,h-2)
    else:
        label=("Sequence: "+",".join(e.pending)+" | Enter confirms | Esc cancels" if e.binding else "Click / Space select | Enter command")
        canvas.write(3,h-2,display(label),ui.SITE_ACCENT,maxlen=w-6)
