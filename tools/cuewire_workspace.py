"""M7.5 opt-in tabbed workspace for the existing CueWire terminal.

The original renderer owns the header/dock/footer and terminal lifecycle.
This layer replaces ONLY the upper content area. No input-device listener,
global key registration, PipeWire setters, audio processing or new process.
Live gain controls are deliberately disabled until the audio engine offers
four independent, measurable gain stages. Demo changes are in-memory only.
"""
from __future__ import annotations

import os
import json
import stat
from pathlib import Path
import re
import textwrap
import time

import cuewire_tui as ui
import cuewire_keymap as keymap
import cuewire_meters as meter
import cuewire_diagnostics as diag
import cuewire_scope_view as scope
import cuewire_pcm_controls as pcm
import cuewire_console as protocol
import cuewire_bind_editor as bind_editor
import cuewire_audio as audio

TABS=("Overview","Devices","Bindings","Library","Mixer","Diagnostics")
GAIN_NAMES=("Voice","Music local","Music send","Master send")
MAX_ENTRIES=512
FOLDER_PROFILE=keymap.DIRECTORY/"cuewire-library-folder-v1.json"


def display(value:object)->str:
    """Safe single-column Unicode text; preserve narrow Cyrillic letters."""
    return ui.terminal_text(str(value).replace("\n","\\n").replace("\r","\\r").replace("\t","\\t"))


def scan_wavs(folder:str)->tuple[Path,...]:
    """Explicit bounded top-level scan only. No decoding, playback or writes."""
    path=Path(folder).expanduser()
    if not path.is_absolute() or path.is_symlink() or not path.is_dir():
        raise ValueError("Use an existing absolute non-symlink directory")
    found=[]
    with os.scandir(path) as items:
        for count,entry in enumerate(items,1):
            if count>MAX_ENTRIES:
                raise ValueError("Folder exceeds 512 entries; choose a smaller folder")
            if audio.supported(entry.name) and entry.is_file(follow_symlinks=False):
                found.append(Path(entry.path))
    return tuple(sorted(found,key=lambda p:(p.name.casefold(),p.name)))


def read_folder()->str:
    keymap.private_directory()
    try:meta=FOLDER_PROFILE.lstat()
    except FileNotFoundError:return ""
    if (not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.getuid()
            or meta.st_mode&0o777!=0o600 or meta.st_size>16384):
        raise ValueError("Unsafe library folder profile")
    data=json.loads(FOLDER_PROFILE.read_text(encoding="utf-8"))
    if (not isinstance(data,dict) or set(data)!={"schema","folder"}
            or data["schema"]!="cuewire-library-folder-v1"
            or not isinstance(data["folder"],str) or not Path(data["folder"]).is_absolute()):
        raise ValueError("Invalid library folder profile")
    return data["folder"]


def save_folder(folder:str)->None:
    scan_wavs(folder)
    keymap.atomic_private(FOLDER_PROFILE,json.dumps(
        {"schema":"cuewire-library-folder-v1","folder":folder},
        ensure_ascii=True,indent=2)+"\n")


def free_slots(files,occupied):
    """Deterministically fill free slots with unassigned files; no overwrite."""
    used=set(occupied.values())
    available=(p for p in files if p not in used)
    return dict(zip((n for n in range(512) if n not in occupied),available))


def cue_number(model:ui.Model)->int|None:
    if isinstance(model,ui.LiveModel):
        if not model.report.connected:
            return None
        match=re.fullmatch(r"Some\(([0-9]{1,3})\)",model.report.active_cue)
        return int(match.group(1)) if match else None
    return model.active_cue


class Workspace:
    def __init__(self,model:ui.Model,cues:tuple[str,...]=()):
        self.model=model
        self.tab=0
        self.tab_targets=[]
        self.scroll=0
        self.gain_row=0
        self.gains=[100,45,35,80]
        self.mapping=keymap.defaults()
        self.keymap_error=""
        self.folder=""
        self.files:tuple[Path,...]=()
        self.staged:dict[int,Path]={}
        self.saved_next:dict[int,Path]={}
        self.library_loaded=False
        self.binding_editor=None
        self.capture_selection=None
        self.free_chords=set()
        self.prepare_current=None
        self.prepare_queue=[]
        self.prepare_poll_at=0.0
        self.prepare_confirm=None
        self.watch=None
        self.auto_import=False
        self.auto_queue={}
        self.deferred={}
        self.restoring=None
        self.auto_current=False
        self.auto_timeouts=0
        self.capture_poll_at=0.0
        # Only the managed launcher knows the exact paths given to Rust.
        # Do not infer active filenames from an edited next-session profile.
        self.running_cues={int(v.partition("=")[0]):Path(v.partition("=")[2]) for v in cues
                           if re.match(r"^(?:0|[1-9][0-9]{0,2})=",v)}
        if not self.live:
            self.running_cues={4:Path("Demo - Thunderstruck.wav")}
            self.files=(Path("/demo/Thunderstruck.wav"),Path("/demo/Sample 2.wav"))
            self.folder="Simulated library"
        self.last_press:int|None=None
        self.press_until=0.0
        self.meters=None
        self.meter_redraw=0.0
        self.scope_snapshot=None
        self.scope_received=0.0
        self.pcm_gains=None
        self.last_gain_refresh=-10.0

    @property
    def live(self)->bool:
        return isinstance(self.model,ui.LiveModel)

    def refresh_mapping(self)->None:
        try:
            self.mapping=keymap.read_profile() if self.live else (
                self.model.demo_keymap if self.model.demo_keymap is not None
                else keymap.defaults())
            self.keymap_error=""
        except (keymap.KeymapError,OSError) as exc:
            self.mapping={}
            self.keymap_error=display(exc)[:120]

    def close_meters(self)->None:
        self.scope_snapshot=None
        self.scope_received=0.0
        if self.meters is not None:
            owned,self.meters=self.meters,None
            owned.close()

    def prepare_request(self,command):
        try:return protocol.request(command,timeout_seconds=.5)
        except (protocol.ConsoleError,OSError) as exc:
            if self.auto_current:return "ERROR request timed out"
            self.model.fail_exit("uncertain preparation request")
            raise RuntimeError("Uncertain preparation state; closing session") from exc

    def start_next_prepare(self):
        if self.prepare_current is not None or not self.prepare_queue:return
        track=self.prepare_queue[0]
        n=next((i for i,p in self.running_cues.items() if p==track),None)
        if n is None:n=self.deferred.get(track)
        if n is None:
            occupied=set(self.running_cues)|set(self.deferred.values())
            n=next((i for i in range(512) if i not in occupied),None)
        if n is None:
            self.prepare_queue.clear()
            raise ValueError("Prepared track capacity reached (512)")
        raw=str(track).encode("utf-8")
        if len(raw)>4096:
            self.prepare_queue.clear()
            raise ValueError("Path exceeds 4096 UTF-8 bytes")
        result=self.prepare_request(f"prepare-track {n} {raw.hex()}")
        if self.auto_current and result=="ERROR request timed out":
            # Never repeat a possibly accepted mutation. Query its outcome.
            self.auto_timeouts=1
        elif result!=f"OK preparing {n}":
            self.prepare_queue.clear()
            if not self.auto_current and (not result.startswith("ERROR ") or result=="ERROR request timed out"):
                self.model.fail_exit("uncertain preparation reply")
            raise ValueError("Preparation refused: "+display(result)[:100])
        self.prepare_queue.pop(0)
        self.prepare_current=(n,track)
        self.prepare_poll_at=0.0

    def request_preparation(self,paths):
        if self.prepare_current is not None or self.prepare_queue:
            raise ValueError("Track preparation running; Enter again when ready")
        paths=sorted(set(paths),key=str)
        if len(paths)+len(self.running_cues)>512:raise ValueError("Prepared track capacity reached (512)")
        self.prepare_queue=[Path(p) for p in paths]
        for path in self.prepare_queue:self.auto_queue.pop(path,None)
        self.prepare_confirm=None
        e=self.binding_editor
        if self.tab==2 and e is not None and e.binding and e.pending and e.field is None and self.model.focus=="window":
            # This is the user's already-confirmed assignment, not playback.
            self.prepare_confirm=(e,frozenset(e.selected),tuple(e.pending),e.free,e.stop)
        try:self.start_next_prepare()
        except (ValueError,RuntimeError,OSError):
            self.prepare_confirm=None;self.prepare_queue.clear()
            raise
        raise ValueError(f"Preparing {len(paths)} tracks · "+("assignment follows when ready" if self.prepare_confirm else "press Enter (or Load) when ready"))

    def poll_preparation(self,now):
        if self.prepare_current is None and self.auto_queue and not self.prepare_queue:
            path=next(iter(self.auto_queue))
            del self.auto_queue[path]
            self.prepare_queue=[path]
            self.auto_current=True
            self.auto_timeouts=0
            try:
                self.start_next_prepare()
            except (ValueError,OSError) as exc:
                self.auto_current=False
                self.deferred.pop(path,None)
                self.prepare_queue.clear()
                self.model.add("Import skipped · "+display(exc)[:96])
            return True
        if self.prepare_current is None or now<self.prepare_poll_at:return False
        self.prepare_poll_at=now+(.08 if self.auto_current else .2)
        n,path=self.prepare_current
        result=self.prepare_request("prepare-poll")
        if self.auto_current and result=="ERROR request timed out":
            self.auto_timeouts+=1
            if self.auto_timeouts<4:
                self.prepare_poll_at=now+.25
                return False
        if result==f"OK preparing {n}":
            self.auto_timeouts=0
            return False
        self.prepare_current=None
        was_deferred=self.deferred.pop(path,None) is not None
        e=self.binding_editor
        if self.auto_current:
            self.auto_current=False
            if result==f"OK prepared {n}":
                self.running_cues[n]=path
                message=f"Ready · {display(path.name)}"
                if was_deferred:self.resume_bindings()
            elif result.startswith(f"ERROR prepare {n}:"):
                message=f"Skipped {display(path.name)} · {display(result)[:96]}"
            else:
                # No confirmed ID. Fail this import only. A different path
                # cannot overwrite an occupied ID in the engine.
                message="Unconfirmed import · "+display(path.name)
            self.model.add(message)
            if e is not None and not e.binding and e.field is None:e.message=message
            return True
        if result==f"OK prepared {n}":
            self.running_cues[n]=path
            if was_deferred and self.prepare_confirm is None:self.resume_bindings()
            if self.prepare_queue:
                try:self.start_next_prepare()
                except (ValueError,RuntimeError) as exc:
                    self.prepare_queue.clear();self.prepare_confirm=None
                    if e is not None:e.message=display(exc)[:120]
                    return True
                if e is not None:e.message="Preparing next track · remaining "+str(len(self.prepare_queue)+1)
            else:
                confirmed,self.prepare_confirm=self.prepare_confirm,None
                if (e is not None and confirmed is not None and self.tab==2 and self.model.focus=="window"
                        and e.binding and e.field is None and confirmed==(e,frozenset(e.selected),tuple(e.pending),e.free,e.stop)):
                    e.handle("ENTER")
                    self.sync_capture()
                elif e is not None:e.message="Prepared; Enter confirms (or Load saved bindings)"
        elif result.startswith(f"ERROR prepare {n}:"):
            self.prepare_queue.clear();self.prepare_confirm=None
            if e is not None:e.message=display(result)[:120]
        else:
            self.prepare_queue.clear();self.prepare_confirm=None
            self.model.fail_exit("unexpected preparation reply")
            raise RuntimeError("Unexpected preparation reply; closing session")
        return True

    def resume_bindings(self):
        # Restore only the initial, unchanged saved map. Never play a
        # partial group or overwrite the operator's subsequent edits.
        e=self.binding_editor
        if self.restoring is None or e is None:return
        groups,stop,free=self.restoring
        if e.dirty or (groups,stop,free)!=(e.groups,e.stop,e.free):
            self.restoring=None
            return
        ready=set(map(str,self.running_cues.values()))
        available=[g for g in groups if all(p in ready for p in g["tracks"])]
        if available!=e.active_groups:
            try:self.activate_groups(available,stop)
            except (ValueError,OSError) as exc:
                self.restoring=None
                self.model.add("Binding restore stopped · "+display(exc)[:96])
                return
            e.active_groups=available
        if available==groups:
            self.restoring=None
            self.model.add("Saved bindings restored")

    def activate_groups(self,groups,stop)->None:
        # Activate only exact prepared paths. Unknown paths are queued
        # for explicit live analysis; the old group map stays unchanged.
        from cuewire_dynamic_hotkeys import bindings,verification,desired,PREFIX,invocation,extend_free,trim_free,FreeMutationError
        invocation()
        mapping=keymap.read_profile()
        rows=bindings()
        tokens={str(row.get("description",""))[len(PREFIX):].split(" ",1)[0]
                for row in rows if str(row.get("description","")).startswith(PREFIX)}
        if len(tokens)!=1 or verification(mapping,next(iter(tokens)),rows,self.free_chords):
            raise ValueError("Managed registrations changed; restart before applying groups")
        active=desired(mapping)
        if active.get("stop")!=stop:
            raise ValueError("Stop key change needs legacy bind stop + session restart")
        allowed={v for a,v in active.items() if a.startswith("cue:")}
        extra={c for g in groups for c in g["gesture"] if c not in allowed}
        if extra and (self.binding_editor is None or not self.binding_editor.free):
            raise ValueError("Chord not registered; enable free to assign extra chords")
        paths={str(p):n for n,p in self.running_cues.items()}
        missing={p for g in groups for p in g["tracks"] if p not in paths}
        if missing:
            if self.binding_editor is None or not self.model.report.connected:
                raise ValueError("Track not prepared")
            self.request_preparation(missing)
        encoded=[]
        for g in groups:
            encoded.append(",".join(c.replace(" ","") for c in g["gesture"])+"="+
                           ",".join(str(paths[p]) for p in g["tracks"]))
        previous=set(self.free_chords)
        if extra-self.free_chords:
            try:
                self.free_chords=extend_free(mapping,next(iter(tokens)),self.free_chords,extra,rows)
            except FreeMutationError:
                self.model.fail_exit("free hotkey mutation failed")
                raise
        try:
            result=protocol.request("group-map "+("|".join(encoded) or "-"),timeout_seconds=.5)
        except protocol.ConsoleError as exc:
            self.model.fail_exit("uncertain group-map acknowledgement")
            raise ValueError("Uncertain group-map acknowledgement; closing session") from exc
        if result!="OK groups applied":
            if previous!=self.free_chords or result=="ERROR request timed out" or not result.startswith("ERROR "):self.model.fail_exit("uncertain group-map reply")
            raise ValueError("Engine rejected group map: "+display(result)[:80])
        if self.free_chords-extra:
            try:self.free_chords=trim_free(mapping,next(iter(tokens)),self.free_chords,extra)
            except (OSError,RuntimeError,ValueError):
                self.model.fail_exit("free hotkey removal failed")
                raise

    def close_library(self):
        if self.watch is not None:
            self.watch.close()
            self.watch=None
        self.auto_queue.clear()
        self.deferred.clear()
        self.restoring=None

    def attach_library(self,folder,watch=None):
        self.close_library()
        if not self.auto_import:return
        try:self.watch=watch or audio.DirectoryWatch(folder)
        except OSError as exc:
            self.model.add("Library updates unavailable · "+display(exc)[:96])

    def queue_unprepared(self,rejected=()):
        if self.watch is None:return
        known=set(self.running_cues.values())|set(rejected)
        for path in self.files:
            if path not in known:self.auto_queue[path]=None

    def read_library_events(self):
        # Called only by select() readiness. Never scan on a timer.
        if self.watch is None:return
        try:
            changed=self.watch.read()
            if changed is None:
                # The kernel lost events. A single bounded snapshot also
                # rechecks replacements whose names and sizes are unchanged.
                changed=set(self.files)|set(scan_wavs(self.folder))
                self.model.add("Library event overflow · reconciling once")
        except (OSError,ValueError) as exc:
            self.close_library()
            self.model.add("Library updates stopped · "+display(exc)[:100])
            return
        if not changed:return
        files=set(self.files)
        e=self.binding_editor
        if e is not None and e.folder!=self.watch.root:e=None
        old=e.items() if e else []
        cursor=old[e.cursor] if e and 0<=e.cursor<len(old) else None
        for path in sorted(changed,key=lambda p:(p.name.casefold(),p.name)):
            try:st=path.lstat()
            except OSError:st=None
            if st is None or not stat.S_ISREG(st.st_mode):
                files.discard(path)
                self.auto_queue.pop(path,None)
                self.deferred.pop(path,None)
                if e is not None:
                    e.meta.pop(path,None)
                    if path in e.selected:
                        e.selected.discard(path)
                        e.binding=False
                        e.pending=[]
                        self.sync_capture()
                continue
            if path not in files and len(files)>=MAX_ENTRIES:
                self.model.add("Library full · choose a smaller directory")
                continue
            files.add(path)
            if e is not None:e.meta[path]=(st.st_size,st.st_mtime_ns)
            self.auto_queue[path]=None
        self.files=tuple(sorted(files,key=lambda p:(p.name.casefold(),p.name)))
        if e is not None:
            e.files=list(self.files)
            items=e.items()
            e.cursor=items.index(cursor) if cursor in items else min(e.cursor,max(0,len(items)-1))
            e.offset=min(e.offset,e.cursor)
            if self.auto_queue and not e.binding and e.field is None:
                e.message=f"Preparing audio · {len(self.auto_queue)} queued"

    def remember_folder(self,folder):
        # Only an explicit directory selection writes a private profile.
        save_folder(folder)
        self.folder=folder
        self.attach_library(folder)
        self.files=scan_wavs(folder)
        self.queue_unprepared()
        self.library_loaded=True

    def restore_state(self,initial_folder=None,*,auto_import=False,watch=None,rejected=(),deferred=None):
        """Called once after the managed PCM engine is ready, never in demo."""
        if not self.live or not self.model.managed:
            raise RuntimeError("State restore requires managed live PCM")
        editor=self.setup_editor(bind_editor.Editor())
        self.binding_editor=editor
        saved=read_folder()
        folder=initial_folder or saved
        self.auto_import=auto_import
        if folder:
            self.attach_library(folder,watch)
            editor.open(folder)
            self.folder=str(editor.folder)
            self.files=tuple(sorted(editor.files,key=lambda p:(p.name.casefold(),p.name)))
            self.library_loaded=True
            self.queue_unprepared(rejected)
        if deferred:
            # Keep the original IDs even when the watcher is unavailable
            # or an explicit cue is outside the current browser directory.
            self.deferred=dict(deferred)
            self.auto_queue={**dict.fromkeys(self.deferred),**self.auto_queue}
            self.model.add(f"Preparing {len(self.deferred)} tracks")
        if rejected:
            self.model.add(f"Skipped {len(rejected)} unavailable tracks")
        # Reading the saved profile never writes or plays a track.
        try:
            bind_editor.PROFILE.lstat()
        except FileNotFoundError:
            pass
        else:
            groups,stop,free=bind_editor.load()
            ready=set(map(str,self.running_cues.values()))
            available=[g for g in groups if all(p in ready for p in g["tracks"])]
            if auto_import and len(available)!=len(groups):
                # Retain the complete saved draft. Never redirect a missing
                # path to another ID or partially play a multi-track group.
                editor.free=free
                self.activate_groups(available,stop)
                editor.groups,editor.stop,editor.loaded=groups,stop,True
                editor.active_groups=available
                needed={Path(p) for g in groups for p in g["tracks"]}
                priority={p:None for p in self.deferred if p in needed}
                if priority:
                    from copy import deepcopy
                    self.restoring=deepcopy((groups,stop,free))
                    self.auto_queue={**priority,**self.auto_queue}
                    editor.message="Restoring bindings as tracks become ready"
                else:
                    editor.message="Unavailable bindings · Load after restoring files"
                self.model.add(editor.message)
            else:
                editor.action("load")
                self.model.add("Saved bindings restored")
        # The initial --library-dir is also an explicit selection. Do not
        # overwrite a previously saved browser directory merely on restart.
        if not saved and initial_folder:
            save_folder(str(editor.folder))
        editor.on_folder=self.remember_folder

    def setup_editor(self,editor):
        if self.live and self.model.managed:
            editor.activate=self.activate_groups
        return editor

    def sync_capture(self)->None:
        if not self.live or not self.model.managed or self.model.terminated:return
        e=self.binding_editor
        selection=(frozenset(e.selected),e.free,e.field,self.model.focus) if self.tab==2 and e is not None and e.binding and e.selected else None
        if selection==self.capture_selection:return
        if self.prepare_current is not None:
            self.prepare_queue.clear();self.prepare_confirm=None
        # A failed acknowledgement is fatal, never fall back to playback.
        mode="on" if selection is not None else "off"
        if protocol.request("capture "+mode,timeout_seconds=.5)!="OK capture "+mode:
            raise RuntimeError("Binding capture state was not acknowledged; closing session")
        self.capture_selection=selection
        self.capture_poll_at=0.0

    def poll_capture(self,now:float,*,force=False)->bool:
        if self.capture_selection is None or (not force and now<self.capture_poll_at):return False
        self.capture_poll_at=now+.08
        response=protocol.request("capture-poll",timeout_seconds=.5)
        prefix="OK capture "
        if not response.startswith(prefix):
            raise RuntimeError("Binding capture lost; closing session")
        value=response[len(prefix):]
        if value=="empty":return False
        e=self.binding_editor
        if e is None:raise RuntimeError("Capture without editor")
        if value=="overflow":
            e.pending=[];e.message="Too many pending keys; enter sequence again"
        elif e.field is None and self.model.focus=="window":
            try:e.captured(value)
            except (ValueError,RuntimeError) as exc:
                e.pending=[];e.message=display(exc)[:120]
        self.sync_capture()
        return True

    def tick(self,now:float)->bool:
        changed=self.poll_preparation(now)
        changed=self.poll_capture(now) or changed
        if self.live and self.tab==4 and now-self.last_gain_refresh>=.5:
            self.last_gain_refresh=now
            previous=self.pcm_gains
            try:
                self.pcm_gains=pcm.read() if self.model.report.connected else None
            except (protocol.ConsoleError,OSError):
                self.pcm_gains=None
            changed=previous!=self.pcm_gains or changed
        if self.meters is None:
            return changed
        try:
            if not self.model.report.connected:
                raise meter.MeterError("Engine disconnected")
            self.meters.pump(now)
        except (meter.MeterError,OSError) as exc:
            self.close_meters()
            self.model.add("METERS STOPPED: "+display(exc)[:72])
            return True
        if now-self.meter_redraw>=.1:
            self.meter_redraw=now
            try:
                snapshot=scope.read()
                if self.scope_snapshot is None or snapshot.cursor!=self.scope_snapshot.cursor:
                    self.scope_received=now
                self.scope_snapshot=snapshot
            except (ValueError,protocol.ConsoleError,OSError):
                self.scope_snapshot=None
            return True
        return False

    def switch(self,index:int)->None:
        if index%len(TABS)!=5:
            self.close_meters()
        next_tab=index%len(TABS)
        if self.tab==2 and next_tab!=2 and self.binding_editor is not None:
            self.binding_editor.action("clear")
            if self.binding_editor.field:self.binding_editor.cancel_field()
            self.prepare_queue.clear();self.prepare_confirm=None
        self.tab=next_tab
        self.scroll=0
        if self.tab==2 and self.binding_editor is None:
            self.binding_editor=self.setup_editor(bind_editor.Editor(allow_io=self.live))
        if self.tab==3 and self.live and not self.library_loaded:
            self.library_loaded=True
            try:
                folder=read_folder()
                if folder:
                    self.files=scan_wavs(folder)
                    self.folder=folder
            except (ValueError,OSError,keymap.KeymapError) as exc:
                self.model.add("LIBRARY NOT LOADED: "+display(exc)[:72])

    def command(self,command:str)->bool:
        """Handle workspace commands only. Original dock/history remain intact."""
        entered=command.strip()
        m=self.model
        if entered in ("binds save","binds save --replace","binds load","binds apply"):
            try:
                self.switch(2)
                self.binding_editor.action("save-replace" if entered.endswith("--replace") else entered.split()[1])
                m.add(display(self.binding_editor.message))
                m.focus="window"
            except (ValueError,OSError,RuntimeError) as exc:
                m.add("REFUSED BINDS: "+display(exc)[:100])
            return True
        if entered=="binds" or entered.startswith("binds "):
            try:
                folder,free=bind_editor.options(entered)
                if self.binding_editor is None:
                    self.binding_editor=self.setup_editor(bind_editor.Editor(folder,free,allow_io=self.live))
                else:
                    # Preserve the live map and unsaved edits across navigation.
                    if folder is not None:self.binding_editor.open(folder)
                    if free and not self.binding_editor.free:self.binding_editor.action("free")
                self.switch(2)
                m.focus="window"
            except (ValueError,OSError,RuntimeError) as exc:
                m.add("REFUSED BINDS: "+display(exc)[:100])
            return True
        if entered in ("meters","meters on","meters off"):
            if entered=="meters off":
                self.close_meters()
                m.add("Meters off; no capture subprocesses requested")
            elif entered=="meters":
                m.add("meters on | meters off (managed LIVE only; RAM, no files)")
            elif not self.live or not m.managed or not m.report.connected:
                m.add("REFUSED: meters need a connected managed LIVE session")
            elif self.meters is not None:
                m.add("Meters already active")
            else:
                self.switch(5)
                try:
                    from cuewire_dynamic_hotkeys import require_inside
                    require_inside()
                    self.meters=meter.Meters(m.report.mic,m.report.virtual_source)
                    m.add("METERS ON: F input + virtual source; no audio files" if m.report.mic=="cuewire-m91-e-source" else "METERS ON: exact physical + virtual source; no audio files")
                except (RuntimeError,OSError) as exc:
                    m.add("REFUSED METERS: "+display(exc)[:72])
            return True
        if entered=="library" or entered.startswith("library "):
            self.switch(3)
            if entered=="library":
                m.add("library /absolute/music/folder | save folder | slots auto | slot 4 1 | save library")
            elif not self.live:
                m.add("DEMO: sample library only; no directory was accessed")
            else:
                try:
                    folder=entered.partition(" ")[2].strip()
                    files=scan_wavs(folder)
                    self.folder=str(Path(folder).expanduser())
                    self.files=files
                    if self.binding_editor is not None and self.binding_editor.on_folder is not None:
                        self.binding_editor.open(self.folder)
                    m.add(f"Library: {len(files)} audio files · no playback")
                except (ValueError,OSError) as exc:
                    m.add("REFUSED LIBRARY: "+display(exc)[:72])
            return True
        if entered=="save folder":
            self.switch(3)
            if not self.live:
                m.add("DEMO: folder kept in memory only")
            elif not self.folder:
                m.add("REFUSED: select library folder first")
            else:
                try:
                    save_folder(self.folder)
                    m.add("Saved local folder; loaded when Library opens")
                except (ValueError,OSError,keymap.KeymapError) as exc:
                    m.add("REFUSED FOLDER: "+display(exc)[:72])
            return True
        if entered=="slots auto":
            self.switch(3)
            try:
                occupied=dict(self.running_cues)
                occupied.update({n:p for p,n in self.deferred.items()})
                if self.live:
                    import cuewire_session as session
                    occupied.update({int(v[0]):Path(v[2:]) for v in session.private_profile_cues()})
                occupied.update(self.saved_next)
                occupied.update(self.staged)
                assignments=free_slots(self.files,occupied)
                self.staged.update(assignments)
                m.add(f"STAGED {len(assignments)} free slots; save library to persist")
            except (RuntimeError,OSError,ValueError) as exc:
                m.add("REFUSED AUTO: "+display(exc)[:72])
            return True
        if entered.startswith("slot "):
            parts=entered.split()
            self.switch(3)
            if (len(parts)!=3 or not re.fullmatch("(?:0|[1-9][0-9]{0,2})",parts[1]) or int(parts[1])>=512
                    or not re.fullmatch("[0-9]{1,3}",parts[2])
                    or not 1<=int(parts[2])<=len(self.files)):
                m.add("REFUSED: slot 4 1 (track 0..511, listed file number)")
                return True
            slot=int(parts[1])
            self.staged[slot]=self.files[int(parts[2])-1]
            m.add(f"STAGED slot {slot}; running audio unchanged")
            return True
        if entered=="save library":
            self.switch(3)
            if not self.staged:
                m.add("No staged cue assignments")
            elif not self.live:
                self.running_cues.update(self.staged)
                self.staged.clear()
                m.add("DEMO: library saved in memory only")
            else:
                try:
                    import cuewire_session as session
                    # Merge with the current local next-session profile.
                    # Explicit command is the only write, never during scan.
                    current={int(v.partition("=")[0]):v.partition("=")[2] for v in session.private_profile_cues()}
                    if not current:
                        current={n:str(p) for n,p in self.running_cues.items()}
                    current.update({n:str(p) for n,p in self.staged.items()})
                    session.write_private_profile(
                        [f"{n}={p}" for n,p in sorted(current.items())],replace=True)
                    self.saved_next={n:Path(p) for n,p in current.items()}
                    self.staged.clear()
                    m.add("Saved private cue profile; applies on next session")
                except (session.SessionError,OSError,ValueError) as exc:
                    m.add("REFUSED SAVE: "+display(exc)[:72])
            return True
        return False

    def handle(self,key:str)->None:
        self._handle(key)
        self.sync_capture()

    def _handle(self,key:str)->None:
        m=self.model
        if m.terminated:
            return
        if key in ("CTRL_C","CTRL_D"):
            ui.apply_key(m,key)
            return
        if key.startswith("MOUSE:"):
            _,button,x,y=key.split(":");x=int(x);y=int(y)
            if m.waiting_quit:return
            if button=="0":
                for rect,index in self.tab_targets:
                    if rect.contains(x,y):
                        m.focus="window";m.command="";m.command_tail=0
                        self.switch(index)
                        return
            if self.tab!=2 or self.binding_editor is None:return
            if m.focus=="command":
                # A browser click leaves the dock without submitting text.
                if button!="0" or self.binding_editor.mouse_target(x,y) is None:return
                m.focus="window";m.command="";m.command_tail=0
            self.binding_editor.handle(key)
            return
        if m.focus=="command":
            # Quit confirmation always belongs to the original model.
            if key=="ENTER" and not m.waiting_quit:
                entered=m.command.strip()
                if self.command(entered):
                    m.command="";m.command_tail=0
                    return
                ui.apply_key(m,key)
                if entered=="keys" or entered.startswith(("keys ","bind ","unbind ")):
                    self.switch(2)
                return
            ui.apply_key(m,key)
            return
        if key in ("TAB","BACKTAB"):
            self.switch(self.tab+(1 if key=="TAB" else -1))
            return
        if self.tab==2 and self.binding_editor is not None:
            if self.binding_editor.field is None and (key==":" or (key=="ENTER" and not self.binding_editor.binding)):
                ui.apply_key(m,key)
            elif key=="ENTER" and self.binding_editor.binding and self.binding_editor.field is None:
                # Drain both bounded queued keys before confirming. This also
                # handles a physical key followed immediately by Enter.
                for _ in range(3):
                    if not self.poll_capture(time.monotonic(),force=True):break
                self.capture_poll_at=0.0
                self.binding_editor.handle(key)
            elif self.binding_editor.handle(key):
                # Esc/q leave the editor interaction, not the top-level tab.
                self.binding_editor.action("clear")
            return
        if self.tab==0:
            ui.apply_key(m,key)
            return
        if self.tab==4:
            if key in ("UP","DOWN"):
                self.gain_row=(self.gain_row+(1 if key=="DOWN" else -1))%4
                return
            if key in ("LEFT","RIGHT"):
                if not self.live:
                    self.gains[self.gain_row]=max(0,min(100,
                        self.gains[self.gain_row]+(5 if key=="RIGHT" else -5)))
                elif self.pcm_gains is not None and m.report.connected:
                    amount=self.pcm_gains.targets[self.gain_row]
                    target=max(0,min(10000,amount+(500 if key=="RIGHT" else -500)))
                    try:
                        self.pcm_gains=pcm.set_gain(self.gain_row,target)
                        m.add(f"PCM gain target {target/100:g}% acknowledged")
                    except (protocol.ConsoleError,OSError) as exc:
                        self.pcm_gains=None
                        m.add("GAIN NOT VERIFIED: "+display(exc)[:65])
                else:
                    m.add("Gain control unavailable in the current live engine")
                return
            if key in "0123456789" and len(key)==1:
                if self.live and m.managed:
                    m.add("Use assigned global NumPad gesture; no implicit slot playback")
                    return
                self.last_press=int(key)
                self.press_until=time.monotonic()+.35
                m.execute("toggle "+key)
                return
            if key==".":
                m.execute("stop")
                return
        elif key in ("UP","DOWN"):
            self.scroll=max(0,self.scroll+(1 if key=="DOWN" else -1))
            return
        elif key in ("LEFT","RIGHT"):
            # Read-only scrolling tabs have no horizontal action.
            return
        ui.apply_key(m,key)

    def rows(self)->list[str]:
        m=self.model
        if self.tab==1:
            if self.live and m.report.connected:
                r=m.report
                return ["LIVE / server-reported node names","",
                        "Physical microphone: "+r.mic,
                        "Monitor: "+r.monitor,
                        "Virtual source: "+r.virtual_source,
                        "Mix input: "+r.mix_input,"",
                        "Socket ACL: "+r.socket_acl,
                        "Control protocol: "+r.protocol,
                        "Run doctor in the dock for graph registration checks.",
                        *[f"{check.result} / {check.name}: {check.detail}"
                          for check in m.graph_checks],
                        "Sample rate, signal levels, XRUNs and measured latency: unavailable.",
                        "Device changes: restart with --mic / --monitor; no automatic switching."]
            return ["Devices / "+("OFFLINE" if self.live else "DEMO"),
                    "No verified physical node names available.",
                    "No device, route or default is changed by this view."]
        if self.tab==2:
            return ["LOCAL keymap / registered state NOT verified",
                    "bind cue:4 F8 | bind cue:4 KP_4 x2 | unbind cue:4",
                    *([self.keymap_error] if self.keymap_error else []),
                    *[f"{a:<8} {self.mapping.get(a,'unassigned')}" for a in keymap.ACTIONS],
                    "PANIC    SUPER+C (protected)",
                    "Global registration/cleanup: separate acceptance gate."]
        if self.tab==3:
            return ["Library / "+(self.folder or "no folder connected"),
                    "library /absolute/path | save folder | slots auto",
                    "slot 4 1 | save library",
                    "Local audio · "+("live updates" if self.watch is not None else "manual refresh")+" · top level only",
                    "NEXT SESSION: staged assignments do not change the live engine.",
                    *[f"RUN {n} -> {p.name}" for n,p in sorted(self.running_cues.items())],
                    *[f"SAVED {n} -> {p.name}" for n,p in sorted(self.saved_next.items())
                      if n not in self.staged],
                    *[f"STAGED {n} -> {p.name}" for n,p in sorted(self.staged.items())],
                    *[f"{i+1:3}  {p.name}" for i,p in enumerate(self.files)]]
        return []


def write_rows(canvas:ui.Canvas,rect:ui.Rect,rows:list[str],offset:int)->int:
    width=max(1,rect.w-4)
    # Wrap instead of cutting device IDs / filenames; scroll over all rows.
    wrapped=[]
    for row in rows:
        wrapped.extend(textwrap.wrap(display(row),width=width,
                                     break_long_words=True,break_on_hyphens=False)
                       or [""])
    capacity=max(0,rect.h-3)
    offset=min(max(0,offset),max(0,len(wrapped)-capacity))
    for i,row in enumerate(wrapped[offset:offset+capacity]):
        canvas.write(rect.x+2,rect.y+2+i,row,ui.MUTED,maxlen=width)
    if len(wrapped)>capacity:
        label=f" {offset+1}-{min(len(wrapped),offset+capacity)}/{len(wrapped)} UP/DOWN "
        canvas.write(rect.x+2,rect.y+rect.h-1,label,ui.SITE_ACCENT,maxlen=width)
    return offset


def mixer_geometry(area:ui.Rect)->tuple[int,int,int,int,int,int]:
    """Adapt to character-cell aspect ratio; preserve title and dock space.

    Returns left x/width, right x/width, key width/height. Key widths
    grow with the available column; key heights grow with free rows.
    Terminal glyph cells are usually roughly twice as tall as wide.
    """
    left=area.x+2
    right=area.x+area.w//2+1
    lw=right-left-2
    rw=area.x+area.w-2-right
    kw=min(19,(rw-4)//3)
    kh=min(6,(area.h-7)//4)
    if kw<5 or kh<3:
        kw=kh=0
    return left,lw,right,rw,kw,kh


def paint_meters(work:Workspace,canvas:ui.Canvas,area:ui.Rect)->None:
    """One measured output envelope; raw input is a reference readout only."""
    left=area.x+2
    width=area.w-4
    bottom=area.y+area.h-2
    now=time.monotonic()
    voice,output=(None,None)
    if work.meters is not None:
        voice,output=work.meters.current(now)

    def detail(level):
        if level is None:
            return "OFF" if work.meters is None else "NO FRESH PCM"
        result=f"RMS {meter.label(level.rms)}  PK {meter.label(level.peak)} dBFS"
        if level.full_scale:
            result+=f" FS {level.full_scale}"
        return result

    canvas.write(left,area.y+1,"VIRTUAL MIC / ACTUAL OUTPUT  |  "+detail(output),
                 diag.OUTPUT_GOLD,True,maxlen=width)
    snapshot=work.scope_snapshot if work.meters is not None and now-work.scope_received<=meter.STALE_S else None
    if work.live and work.model.report.mic=="cuewire-m91-e-source":
        raw=("VOICE / SEND (mixer) | F " if snapshot else "VOICE / F INPUT | ")+detail(voice)
    else:
        raw=("VOICE / SEND (mixer) | RAW " if snapshot else "VOICE / RAW INPUT | ")+detail(voice)
    music="MUSIC / SEND (mixer)" if snapshot else "MUSIC / SEND (not isolated)  |  N/A"
    canvas.write(left,area.y+2,raw,(238,105,108),maxlen=width)
    if width>=len(raw)+len(music)+4:
        canvas.write(left+width-len(music),area.y+2,music,(105,162,244))
        top=area.y+3
    else:
        canvas.write(left,area.y+3,music,(105,162,244),maxlen=width)
        top=area.y+4
    height=max(0,bottom-top)
    if height>0:
        if output is not None and output.folded:
            diag.layered_wave(canvas,left,top,width,height,
                              snapshot.voice if snapshot else (voice.folded if voice else ()),
                              snapshot.music if snapshot else (),output.folded)
        elif output is not None and output.frame_peaks:
            diag.standing_wave(canvas,left,top,width,height,output.frame_peaks)
        else:
            message=("[ meters on to measure output ]" if work.meters is None
                     else "[ waiting for fresh output PCM ]")
            canvas.write(left+max(0,(width-len(message))//2),
                         top+height//2,message,ui.MUTED,maxlen=width)
    # Never describe the gold envelope as the sum of two separately
    # measured branches: only the virtual source is actually measured.
    footer=("even magnitude coverage / independent output contour | no files | " if output is not None and output.folded else "100ms / peak envelope | no files | ")+("normalization: query normalization" if work.live else "normalization OFF")
    canvas.write(left,bottom,footer,ui.MUTED,maxlen=width)


def paint(work:Workspace,width:int,height:int,seconds:float=0.0):
    m=work.model
    work.tab_targets=[]
    canvas,geo=ui.paint(m,width,height,seconds,workspace_nav=True)
    if not geo.adequate:
        return canvas,geo
    # Retain the original command dock and footer byte-for-byte.
    # Only the upper header/navigation and workspace content are changed.
    canvas.write(2,1,"QUENDORIS / CUEWIRE M9.6e".ljust(30),ui.SITE_ACCENT,True)
    for x in range(2,width-2):
        canvas.cell(x,2," ")
    x=2
    for i,name in enumerate(TABS):
        short=("Overview","Devices","Bindings","Library","Mixer","Diag")[i] if width<76 else name
        label=("["+short+"]" if i==work.tab else " "+short+" ")
        canvas.write(x,2,label,ui.SITE_ACCENT if i==work.tab else ui.MUTED,
                     bold=i==work.tab)
        actual=min(len(label),max(0,width-2-x))
        if actual:work.tab_targets.append((ui.Rect(x,2,actual,1),i))
        x+=len(label)+1
    if work.tab==0:
        return canvas,geo
    area=ui.Rect(2,4,width-4,geo.dock.y-5)
    # Clear the old six-panel glyphs but retain the atmospheric backdrop.
    for yy in range(area.y,area.y+area.h):
        for xx in range(area.x,area.x+area.w):
            canvas.cell(xx,yy," ",bg=ui.field_color(xx,yy,width,height,
                                                  seconds if m.motion else 0.0))
    canvas.rect(area,True,fill_alpha=.66)
    canvas.write(area.x+2,area.y," "+TABS[work.tab]+" ",ui.SITE_ACCENT,True)
    if work.tab==2 and work.binding_editor is not None:
        # Paint strictly inside the workspace: preserve navigation and dock.
        view=ui.Canvas(area.w,area.h,0.)
        bind_editor.paint(work.binding_editor,view)
        for yy,row in enumerate(view.cells):
            canvas.cells[area.y+yy][area.x:area.x+area.w]=row
        e=work.binding_editor
        e.targets=[(ui.Rect(q.x+area.x,q.y+area.y,q.w,q.h),k,v) for q,k,v in e.targets]
        e.tree_right=getattr(e,"tree_right",0)+area.x
        return canvas,geo
    if work.tab==5:
        paint_meters(work,canvas,area)
        return canvas,geo
    if work.tab!=4:
        work.scroll=write_rows(canvas,area,work.rows(),work.scroll)
        return canvas,geo
    left,left_width,right,right_width,key_w,key_h=mixer_geometry(area)
    interior_bottom=area.y+area.h-2
    # Distribute the four strips across usable vertical space. Align
    # their baseline with the keypad instead of leaving a large void.
    available=not work.live or (work.pcm_gains is not None and m.report.connected)
    canvas.write(left,area.y+1,"GAIN / "+("PCM TARGETS" if available and work.live else "DEMO" if available else "UNAVAILABLE"),
                 ui.SITE_ACCENT if available else ui.WARN,True,maxlen=left_width)
    strips=area.h>=15
    spacing=max(2,min(5,(area.h-5)//4)) if strips else 1
    for i,label in enumerate(GAIN_NAMES):
        y=area.y+2+i*spacing
        mark=">" if i==work.gain_row else " "
        amount=(work.pcm_gains.targets[i]/100 if work.live and available else work.gains[i])
        value=f"{amount:g}%" if available else "N/A"
        color=ui.SITE_ACCENT if i==work.gain_row else ui.MUTED
        if strips:
            n=max(1,left_width-4)
            filled=int(amount*n//100)
            bar="─"*n if not available else "━"*filled+"─"*(n-filled)
            canvas.write(left,y,f"{mark} {label}  {value}",color,
                         maxlen=left_width)
            canvas.write(left+2,y+1,bar,
                         ui.SITE_ACCENT if available else ui.BORDER,
                         maxlen=left_width-2)
        else:
            n=max(1,min(8,left_width-20))
            filled=int(amount*n//100)
            bar="-"*n if not available else "#"*filled+"-"*(n-filled)
            canvas.write(left,y,f"{mark}{label:<12} [{bar}] {value}",
                         color,maxlen=left_width)
    hint_y=min(interior_bottom,area.y+3+4*spacing)
    hint=("UP/DOWN select; LEFT/RIGHT +/-5%" if available else "Diagnostics: meters on")
    canvas.write(left,hint_y,hint,ui.MUTED,maxlen=left_width)
    if work.live and available and hint_y+1<=interior_bottom:
        canvas.write(left,hint_y+1,f"PCM clock {work.pcm_gains.clock} | cue underruns {work.pcm_gains.underruns}",ui.MUTED,maxlen=left_width)
    active=cue_number(m)
    if work.live and m.managed:
        canvas.write(right,area.y+1,"NOW PLAYING",ui.SITE_ACCENT,True,maxlen=right_width)
        path=work.running_cues.get(active)
        track=path.name if path else "No active cue" if active is None else "Track name unavailable"
        if not m.report.connected:track="Disconnected"
        lines=textwrap.wrap(display(track),width=max(1,right_width))
        for i,line in enumerate(lines[:max(0,interior_bottom-area.y-3)]):
            canvas.write(right,area.y+3+i,line,ui.TEXT,maxlen=right_width)
        y=area.y+4+len(lines)
        if path and work.binding_editor is not None:
            for group in work.binding_editor.active_groups:
                if str(path) in group["tracks"]:
                    canvas.write(right,y,"Assigned: "+", ".join(group["gesture"]),ui.MUTED,maxlen=right_width)
                    y+=1;break
        if y+1<=interior_bottom:
            canvas.write(right,y+1,"Bindings: choose your own gestures",ui.MUTED,maxlen=right_width)
        return canvas,geo
    canvas.write(right,area.y+1,"NUMPAD / CUE STATE",ui.SITE_ACCENT,True,maxlen=right_width)
    big=key_w>0
    # Center the keypad within its allocated column, including wide zero.
    keypad_w=3*key_w+4 if big else 13
    keypad_x=right+max(0,(right_width-keypad_w)//2)
    gap=2 if big else 0
    for row,nums in enumerate(((7,8,9),(4,5,6),(1,2,3),(0,None,-1))):
        for col,num in enumerate(nums):
            if num is None:
                continue
            pressed=(num==work.last_press and time.monotonic()<work.press_until)
            playing=(num==active)
            if big:
                box=ui.Rect(keypad_x+col*(key_w+gap),area.y+2+row*key_h,
                            2*key_w+gap if num==0 else key_w,key_h)
                canvas.rect(box,playing or pressed,fill_alpha=.85)
                label="." if num==-1 else str(num)
                canvas.write(box.x+box.w//2,box.y+box.h//2,label,
                             ui.SITE_ACCENT if playing or pressed else ui.MUTED,
                             bold=playing or pressed,maxlen=1)
            else:
                label=("<"+str(num)+">" if playing else
                       " . " if num==-1 else "["+str(num)+"]")
                canvas.write(keypad_x+col*5,area.y+2+row,label,
                             ui.SITE_ACCENT if playing or pressed else ui.MUTED,
                             bold=playing or pressed,maxlen=3)
    title_y=area.y+(3+4*key_h if big else 6)
    canvas.write(right,title_y,"NOW PLAYING / "+("LIVE" if work.live else "DEMO"),
                 ui.SITE_ACCENT,True,maxlen=right_width)
    if active is None:
        track="Unknown / disconnected" if work.live and not m.report.connected else "No active cue"
    else:
        path=work.running_cues.get(active)
        track=f"#{active} "+(path.name if path else "(filename not reported)")
    max_lines=max(0,interior_bottom-title_y)
    for i,line in enumerate(textwrap.wrap(display(track),width=max(1,right_width))[:max_lines]):
        canvas.write(right,title_y+1+i,line,ui.TEXT,maxlen=right_width)
    return canvas,geo
