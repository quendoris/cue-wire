#!/usr/bin/env python3
"""M7.6 transient Lua hotkeys, explicitly opt-in; no config edits or daemon.

Inside the existing marked scope: install per-session Lua handles.
Outside the scope: release those handles even after scope SIGKILL.
Every dispatcher is tied to the systemd InvocationID, not a reusable
socket name. No keyboard events, keycodes from input, or audio are read.
Hyprland 0.56 reports __lua, 0.57 reports HL.Dispatcher(exec_cmd).
Both expose opaque Lua registry IDs.
"""
from __future__ import annotations

from contextlib import contextmanager
import argparse
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import socket
import stat
import subprocess
import sys
import time

import cuewire_keymap as keymap
import cuewire_console as protocol

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=Path(__file__).resolve()
SCOPE="cuewire-hotkeys.scope"
LABEL="CueWire Hotkeys Scoped Foreground"
GLOBAL="__cuewire_dynamic_m76"
PREFIX="CueWire M7.6 "
HEX=re.compile(r"[0-9a-f]{32}\Z")
BITS={"SHIFT":1,"CTRL":4,"ALT":8,"SUPER":64}
NUMPAD_ALIASES={
    "KP_0":"KP_INSERT","KP_1":"KP_END","KP_2":"KP_DOWN",
    "KP_3":"KP_NEXT","KP_4":"KP_LEFT","KP_5":"KP_BEGIN",
    "KP_6":"KP_RIGHT","KP_7":"KP_HOME","KP_8":"KP_UP",
    "KP_9":"KP_PRIOR","KP_DECIMAL":"KP_DELETE",
}


class HotkeyError(RuntimeError):
    pass


def call(argv:list[str],timeout:float=2.5)->str:
    try:
        result=subprocess.run(argv,stdin=subprocess.DEVNULL,
                              capture_output=True,text=True,
                              timeout=timeout,check=False)
    except (OSError,subprocess.TimeoutExpired,UnicodeError) as exc:
        raise HotkeyError("Command unavailable or timed out: "+argv[0]) from exc
    if result.returncode or len(result.stdout)>512*1024:
        raise HotkeyError("Command failed or result too large: "+argv[0])
    return result.stdout.strip()


def bindings()->list[dict]:
    try:
        rows=json.loads(call(["hyprctl","-j","binds"]))
    except ValueError as exc:
        raise HotkeyError("Invalid Hyprland bind JSON") from exc
    if not isinstance(rows,list) or not all(isinstance(x,dict) for x in rows):
        raise HotkeyError("Unrecognized Hyprland bind list")
    return rows


def lua_eval(code:str)->None:
    answer=call(["hyprctl","eval",code])
    if answer!="ok":
        raise HotkeyError("Hyprland Lua eval was not acknowledged: "+answer[:160])


def require_lua()->None:
    info=call(["hyprctl","status"])
    if not re.search(r"(?m)^\s*configProvider:\s*lua\s*$",info):
        raise HotkeyError("Active Hyprland config provider is not Lua")


def invocation()->str:
    data=call(["systemctl","--user","show",SCOPE,
               "--property=Description,Transient,ActiveState,InvocationID"])
    rows=dict(line.split("=",1) for line in data.splitlines() if "=" in line)
    ident=rows.get("InvocationID","")
    if (rows.get("Description")!=LABEL or rows.get("Transient")!="yes"
            or rows.get("ActiveState")!="active" or not HEX.fullmatch(ident)
            or ident=="0"*32):
        raise HotkeyError("No verified active CueWire invocation")
    return ident


def require_inside()->None:
    # Unit name alone does not establish that the caller belongs to it.
    actual=Path("/proc/self/cgroup").read_text()
    if not any(line.rstrip().endswith("/"+SCOPE)
               for line in actual.splitlines()):
        raise HotkeyError("Hotkey install must run INSIDE the managed scope")


def desired(mapping:dict[str,str])->dict[str,str]:
    return {**{a:keymap.chord_of(v) for a,v in keymap.validate(mapping).items()},"panic":"SUPER + C"}


# Hyprland can resolve keypad binds through the XKB translation state
# rather than the actual NumLock state of the keyboard. Both symbolic
# forms are therefore registered to the SAME action, never to two actions.
# No physical key events are observed by CueWire.
ALIAS_SPELLINGS={
    "KP_INSERT":"KP_Insert","KP_END":"KP_End","KP_DOWN":"KP_Down",
    "KP_NEXT":"KP_Next","KP_LEFT":"KP_Left","KP_BEGIN":"KP_Begin",
    "KP_RIGHT":"KP_Right","KP_HOME":"KP_Home","KP_UP":"KP_Up",
    "KP_PRIOR":"KP_Prior","KP_DELETE":"KP_Delete",
}


def registrations(mapping:dict[str,str])->list[tuple[str,str,str]]:
    """(action, actual keysym chord, description suffix)."""
    result=[]
    entries=desired(mapping)
    for action in ("panic",*keymap.ACTIONS):
        if action not in entries:
            continue
        chord=entries[action]
        result.append((action,chord,action))
        parts=chord.split(" + ")
        alias=NUMPAD_ALIASES.get(parts[-1].upper())
        if alias:
            alternative=" + ".join([*parts[:-1],ALIAS_SPELLINGS[alias]])
            result.append((action,alternative,action+" alias"))
    return result


def split(chord:str)->tuple[str,int,bool]:
    parts=chord.split(" + ")
    base=parts[-1].upper()
    return base,sum(BITS[x] for x in parts[:-1]),chord in keymap.KEYS


def base_of(row:dict)->str:
    return str(row.get("key","")).split("+")[-1].strip().upper()


def conflicts(mapping:dict[str,str],existing:list[dict])->list[str]:
    """Do not exempt old static CueWire binds. Shift+Super+C is distinct.

    The 0.56.2 JSON omits ignore_mods, so same-base custom chords are
    conservatively refused, except the known migrated Super+Shift+C
    window-close chord. For that case a reported ignore_mods is rejected.
    Numeric-only / multi-key chords cannot be certified by this scanner.
    """
    return chord_conflicts(desired(mapping),existing)


def chord_conflicts(entries:dict[str,str],existing:list[dict],*,allow_owned=False)->list[str]:
    result=[]
    for row in existing:
        if not isinstance(row,dict):
            raise HotkeyError("Malformed bind row")
        key=base_of(row)
        desc=str(row.get("description",""))
        if desc.startswith(PREFIX) and not allow_owned:
            result.append("Previous dynamic CueWire bindings remain; use recover")
        if row.get("mouse") or key.startswith(("MOUSE:","SWITCH:","MOUSE_")):
            continue
        for action,chord in entries.items():
            base,mask,ignore=split(chord)
            if key not in (base,NUMPAD_ALIASES.get(base,base)):
                # Opaque code: binds may overlap the intended physical
                # keypad; refuse rather than claiming exact clearance.
                if key.startswith("CODE:") or (
                    not key and isinstance(row.get("keycode"),int)
                    and row["keycode"]>0):
                    result.append("Opaque physical-key bind: cannot certify conflicts")
                continue
            foreign_mask=row.get("modmask")
            foreign_ignore=bool(row.get("ignore_mods") or row.get("ignoreMods"))
            if (action=="panic" and foreign_mask==65 and not foreign_ignore
                    and key=="C"):
                # Migrated user window-force-close is Super+Shift+C.
                continue
            result.append(f"{chord}: existing {key} bind (mask {foreign_mask})")
    return sorted(set(result))


def validate_token(token:str)->str:
    if not HEX.fullmatch(token):
        raise HotkeyError("Invalid session token")
    return token


def description(token:str,action:str)->str:
    return PREFIX+validate_token(token)+" "+action


def lua_string(value:str)->str:
    if not value.isascii() or any(ord(c)<32 for c in value):
        raise HotkeyError("Unsafe non-ASCII control string")
    return json.dumps(value,ensure_ascii=True)


def render_install(mapping:dict[str,str],token:str,ident:str)->str:
    validate_token(token)
    validate_token(ident)
    canonical=keymap.validate(mapping)
    entries=desired(canonical)
    lines=[
        f"assert(_G.{GLOBAL} == nil, 'CueWire dynamic owner already exists')",
        f"local owner = {{ token = {lua_string(token)}, handles = {{}}, free_handles = {{}} }}",
        f"_G.{GLOBAL} = owner",
    ]
    # Panic FIRST, so startup is interruptible as early as possible.
    for action,chord,suffix in registrations(mapping):
        _,_,ignore=split(entries[action])
        target=("double:"+action[-1] if canonical.get(action,"").endswith(" x2") else action)
        args=[sys.executable,str(SCRIPT),"dispatch",ident,target]
        if action=="panic":args.append(token)
        elif action.startswith("cue:"):args.append(entries[action].replace(" ",""))
        command=shlex.join(args)
        flags=("{ dont_inhibit = true, repeating = false, "
               +("ignore_mods = true, " if ignore else "")
               +"description = "+lua_string(description(token,suffix))+" }")
        lines.append("owner.handles[#owner.handles + 1] = assert(hl.bind("
                     +lua_string(chord)+", hl.dsp.exec_cmd("
                     +lua_string(command)+"), "+flags+"))")
    return "; ".join(lines)


def marked(rows:list[dict],token:str)->list[dict]:
    prefix=PREFIX+validate_token(token)+" "
    return [row for row in rows
            if str(row.get("description","")).startswith(prefix)]


# v0.56.2 stores "__lua"; v0.57 stores tostring(dispatcher).
# Both are backed by a numeric Lua reference. Only our exact exec_cmd
# dispatcher is accepted in the newer representation.
EXEC_DISPATCHERS=frozenset(("__lua","HL.Dispatcher(exec_cmd)"))


def verification(mapping:dict[str,str],token:str,rows:list[dict],extra=())->list[str]:
    owned=marked(rows,token)
    problems=[]
    expected=registrations(mapping)+free_registrations(extra)
    if len(owned)!=len(expected):
        problems.append(f"Expected {len(expected)} registrations, found {len(owned)}")
    for action,chord,suffix in expected:
        base,mask,_=split(chord)
        labelled=[r for r in owned if r.get("description")==description(token,suffix)]
        if len(labelled)!=1:
            problems.append(f"{chord}: expected 1 owned label, found {len(labelled)}")
            continue
        row=labelled[0]
        issues=[]
        if row.get("dispatcher") not in EXEC_DISPATCHERS:
            issues.append("dispatcher="+repr(row.get("dispatcher"))[:100])
        if not re.fullmatch(r"[0-9]+",str(row.get("arg",""))):
            issues.append("invalid Lua reference")
        if base_of(row)!=base:
            issues.append("key="+repr(row.get("key"))[:60]+" expected "+base)
        if row.get("modmask")!=mask:
            issues.append("mask="+repr(row.get("modmask"))[:40]+f" expected {mask}")
        if row.get("submap","") not in ("","default"):
            issues.append("unexpected submap")
        if row.get("release") or row.get("repeat") or row.get("mouse") or row.get("catch_all"):
            issues.append("unexpected release/repeat/mouse/catchall flag")
        if issues:
            problems.append(chord+": "+", ".join(issues))
    return problems


class FreeMutationError(HotkeyError):
    """Registration may be partial: the foreground owner must shut down."""


def free_registrations(chords)->list[tuple[str,str,str]]:
    result=[]
    for chord in sorted(set(chords)):
        canonical=keymap.parse_key(chord)
        if canonical!=chord or canonical.endswith(" x2") or canonical in keymap.KEYS or canonical in ("CTRL + C","CTRL + D"):
            raise HotkeyError("Invalid extra free chord")
        label="free:"+canonical.replace(" ","")
        result.append(("cue:0",canonical,label))
        parts=canonical.split(" + ")
        alias=NUMPAD_ALIASES.get(parts[-1].upper())
        if alias:result.append(("cue:0"," + ".join([*parts[:-1],ALIAS_SPELLINGS[alias]]),label+" alias"))
    return result


def render_free_add(chords,token,ident)->str:
    validate_token(token);validate_token(ident)
    lines=[f"local owner = assert(_G.{GLOBAL})",
           f"assert(owner.token == {lua_string(token)}, 'CueWire owner changed')"]
    chords=sorted(set(chords))
    for chord in chords:
        c=lua_string(chord.replace(" ",""))
        lines.append(f"assert(owner.free_handles[{c}] == nil); owner.free_handles[{c}] = {{}}")
    for action,actual,label in free_registrations(chords):
        canonical=label.split(" ",1)[0][5:]
        command=shlex.join([sys.executable,str(SCRIPT),"dispatch",ident,action,canonical])
        flags=("{ dont_inhibit = true, repeating = false, description = "+
               lua_string(description(token,label))+" }")
        c=lua_string(canonical)
        lines.append("do local h = assert(hl.bind("+lua_string(actual)+
                     ", hl.dsp.exec_cmd("+lua_string(command)+"), "+flags+")); "+
                     "owner.handles[#owner.handles + 1] = h; "+
                     f"local hs = owner.free_handles[{c}]; hs[#hs + 1] = h end")
    return "; ".join(lines)


def extend_free(mapping,token,known,wanted,rows=None):
    """Register only explicitly confirmed chords in the existing owner.
    Never grab a physical keyboard or install a catch-all binding.
    An uncertain partial change is fatal to the enclosing session.
    """
    require_inside()
    require_lua()
    ident=invocation()
    known=set(known);wanted=set(wanted)
    if len(known|wanted)>200:raise HotkeyError("Too many free registrations")
    current=bindings() if rows is None else rows
    if verification(mapping,token,current,known):
        raise HotkeyError("Managed registration changed")
    extra=wanted-known
    if not extra:return known
    free_registrations(extra)  # validates before mutation
    hazards=chord_conflicts({c:c for c in extra},current,allow_owned=True)
    if hazards:raise HotkeyError("Free chord conflicts: "+"; ".join(hazards[:5]))
    # The original guardian already knows this exact token; all added
    # handles join its list before any subsequent validation.
    try:
        lua_eval(render_free_add(extra,token,ident))
        if verification(mapping,token,bindings(),known|extra):
            raise HotkeyError("Free registration not verified")
    except (HotkeyError,OSError,RuntimeError) as exc:
        raise FreeMutationError("Free registration uncertain; stop owned session") from exc
    return known|extra


def render_free_remove(chords,token):
    validate_token(token)
    lines=[f"local owner = assert(_G.{GLOBAL})",
           f"assert(owner.token == {lua_string(token)}, 'CueWire owner changed')"]
    for chord in sorted(set(chords)):
        free_registrations([chord])
        c=lua_string(chord.replace(" ",""))
        lines.append(f"for _, h in ipairs(assert(owner.free_handles[{c}])) do "+
                     "local found = nil; for i, v in ipairs(owner.handles) do "+
                     "if v == h then found = i; break end end; assert(found); "+
                     "h:unbind(); table.remove(owner.handles, found) end; "+
                     f"owner.free_handles[{c}] = nil")
    return "; ".join(lines)


def trim_free(mapping,token,known,wanted):
    """Release only removed explicitly owned extra handles."""
    known=set(known);wanted=set(wanted);removed=known-wanted
    if not removed:return known
    require_inside();invocation()
    current=bindings()
    if verification(mapping,token,current,known):
        raise FreeMutationError("Free ownership changed before release")
    owned=marked(current,token)
    labels={description(token,suffix) for _,_,suffix in free_registrations(removed)}
    dropping=[row for row in owned if row.get("description") in labels]
    foreign=[r for r in current if r not in owned]
    if any(base_of(a)==base_of(b) and a.get("modmask")==b.get("modmask")
           for a in dropping for b in foreign):
        raise FreeMutationError("Foreign duplicate prevents safe free release")
    try:
        lua_eval(render_free_remove(removed,token))
        if verification(mapping,token,bindings(),wanted):
            raise HotkeyError("Free release not verified")
    except (HotkeyError,OSError,RuntimeError) as exc:
        raise FreeMutationError("Free release uncertain; stop owned session") from exc
    return wanted


def install(mapping:dict[str,str],token:str)->None:
    require_inside()
    require_lua()
    ident=invocation()
    hazards=conflicts(mapping,bindings())
    if hazards:
        raise HotkeyError("Conflicting bindings: "+"; ".join(hazards))
    # The outer guardian knows token BEFORE this call, including partial
    # Lua registration failures and SIGKILL during registration.
    lua_eval(render_install(mapping,token,ident))
    errors=verification(mapping,token,bindings())
    if errors:
        # Keep the failure visible before the outer guardian removes binds.
        raise HotkeyError("Registration not verified: "+"; ".join(errors[:5])+
                          (f"; {len(errors)} total issues" if len(errors)>5 else ""))


def render_release(token:str,disable_only:bool=False)->str:
    token=validate_token(token)
    method="h:set_enabled(false)" if disable_only else "h:unbind()"
    return (
        f"local owner = _G.{GLOBAL}; "
        f"if owner and owner.token == {lua_string(token)} then "
        f"for _, h in ipairs(owner.handles) do {method} end; "
        +("" if disable_only else f"_G.{GLOBAL} = nil; ")
        +"end"
    )


def release(token:str)->None:
    """Remove only our remembered handles; never use global hl.unbind.

    Older handle implementations may remove by chord. If someone added
    a foreign matching chord mid-session, disable the own handles and
    report a cleanup failure rather than risk deleting foreign binds.
    """
    rows=bindings()
    owned=marked(rows,token)
    foreign=[b for b in rows if b not in owned]
    overlap=any(base_of(a)==base_of(b) and a.get("modmask")==b.get("modmask")
                for a in owned for b in foreign)
    if overlap:
        lua_eval(render_release(token,disable_only=True))
        raise HotkeyError("Foreign duplicate appeared; own binds disabled, "
                          "not removed. Review and reload config manually.")
    lua_eval(render_release(token))
    if marked(bindings(),token):
        raise HotkeyError("Temporary binds still registered; run recover")


def dispatch(ident:str,action:str,chord:str|None=None)->int:
    """Short-lived helper from Hyprland, not a resident keyboard process."""
    validate_token(ident)
    if action not in (*keymap.ACTIONS,"panic") and not re.fullmatch(r"double:[0-9]",action):
        raise HotkeyError("Invalid control action")
    # A stale callback must not control another session after restart.
    if invocation()!=ident:
        raise HotkeyError("Stale CueWire invocation; action refused")
    if chord is not None and action!="panic" and (action=="stop" or keymap.parse_key(chord).replace(" ","")!=chord):
        raise HotkeyError("Invalid managed chord")
    if action=="panic":
        # The scope InvocationID was authenticated above. The token connects
        # only this registration to its private foreground session.
        if chord is not None:
            validate_token(chord)
            try:
                import cuewire_crash as crash
                crash.panic_marker(runtime_directory(),chord,ident)
            except (OSError,RuntimeError,ValueError):
                pass  # Emergency kill always takes precedence over logging.
        call(["bash",str(ROOT/"tools/cuewire_scope.sh"),"emergency"],timeout=3)
    else:
        command="stop" if action=="stop" else ("tap " if action.startswith("double:") else "toggle ")+action[-1]
        if chord is not None:
            mode="double" if action.startswith("double:") else "single"
            command=f"hotkey {action[-1]} {mode} {chord}"
        result=protocol.request(command,timeout_seconds=0.5)
        if not result.startswith("OK "):
            raise HotkeyError("CueWire refused control action")
    return 0


def require_inactive()->None:
    # The scope can remain in deactivating briefly after emergency kill.
    # Never infer inactivity merely from an unsuccessful systemctl call.
    deadline=time.monotonic()+2.0
    while True:
        raw=call(["systemctl","--user","show",SCOPE,"--property=ActiveState"])
        if raw in ("ActiveState=inactive","ActiveState=failed"):
            return
        if raw!="ActiveState=deactivating" or time.monotonic()>=deadline:
            raise HotkeyError("Cannot prove CueWire scope inactive: "+raw[:80])
        time.sleep(.08)


def runtime_directory()->Path:
    raw=os.environ.get("XDG_RUNTIME_DIR","")
    p=Path(raw)
    if not p.is_absolute():
        raise HotkeyError("Missing absolute XDG_RUNTIME_DIR")
    meta=p.lstat()
    if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid!=os.getuid()
            or meta.st_mode&0o022):
        raise HotkeyError("Unsafe runtime directory")
    return p


@contextmanager
def runtime_lock(directory:Path):
    """Serialize prepared builds, managed launch and orphan cleanup."""
    fd=os.open(directory/"cuewire-dynamic.lock",
               os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    try:
        meta=os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.getuid()
                or stat.S_IMODE(meta.st_mode)!=0o600 or meta.st_nlink!=1):
            raise HotkeyError("Unsafe runtime lock")
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise HotkeyError("CueWire session or preparation already running") from exc
        yield
    finally:
        os.close(fd)


def clean_stale_socket()->bool:
    """Caller holds runtime_lock. Only ECONNREFUSED proves a stale stream."""
    require_inactive()
    p=runtime_directory()/"cuewire-v0.1.sock"
    try:before=p.lstat()
    except FileNotFoundError:return False
    if (not stat.S_ISSOCK(before.st_mode) or before.st_uid!=os.getuid()
            or stat.S_IMODE(before.st_mode)!=0o600 or before.st_nlink!=1):
        raise HotkeyError("Unexpected runtime endpoint, left untouched")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as probe:
        probe.settimeout(.15)
        try:probe.connect(str(p))
        except OSError as exc:
            if exc.errno==errno.ENOENT:return False
            if exc.errno!=errno.ECONNREFUSED:
                raise HotkeyError("Socket liveness uncertain, left untouched") from exc
        else:
            raise HotkeyError("CueWire socket still listening, left untouched")
    # Another process can bind before listen(). A live kernel endpoint
    # under this pathname is never an orphan, even on ECONNREFUSED.
    with open("/proc/net/unix","rb") as entries:
        for line in entries:
            row=line.rstrip(b"\n").split(None,7)
            if len(row)==8 and row[7]==os.fsencode(p):
                raise HotkeyError("CueWire socket is still bound, left untouched")
    try:now=p.lstat()
    except FileNotFoundError:return False
    def identity(st):
        return st.st_dev,st.st_ino,st.st_ctime_ns,st.st_uid,st.st_mode,st.st_nlink
    if identity(now)!=identity(before):
        raise HotkeyError("Socket changed during verification")
    p.unlink()
    return True


def recover_handles(rows,*,pending=(),manual=False):
    """Only release handles belonging to our Lua owner and exact token."""
    tagged=[str(r.get("description","")) for r in rows
            if str(r.get("description","")).startswith(PREFIX)]
    if not tagged and not pending and not manual:return rows
    require_inactive()
    tokens=set()
    for desc in tagged:
        match=re.fullmatch(re.escape(PREFIX)+r"([0-9a-f]{32}) (?:cue:[0-9]|stop|panic|free:[A-Za-z0-9_+]{1,80})(?: alias)?",desc)
        if not match:raise HotkeyError("Unidentified dynamic registrations remain")
        tokens.add(match.group(1))
    for token in tokens:release(token)
    # Interrupted before the first registration. Match the exact pending
    # session token before removing its empty owner on automatic recovery.
    for token in set(pending)-tokens:
        lua_eval(render_release(token))
    if manual:
        lua_eval(f"local o = _G.{GLOBAL}; if o and #o.handles == 0 then _G.{GLOBAL} = nil end")
    rows=bindings()
    if any(str(row.get("description","")).startswith(PREFIX) for row in rows):
        raise HotkeyError("Unidentified dynamic registrations remain")
    return rows


def recover()->None:
    """Manual recovery if the outer guardian itself was killed."""
    with runtime_lock(runtime_directory()):
        clean_stale_socket()
        recover_handles(bindings(),manual=True)
        import cuewire_crash as crash
        for saved in crash.recover(ROOT,runtime_directory()):
            print("[cuewire] Recovered unfinished crash journal: "+str(saved))
        print("PASS: no remaining identified temporary CueWire bindings")


def main(argv:list[str]|None=None)->int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("check","status","recover","dispatch","probe"))
    p.add_argument("args",nargs="*")
    a=p.parse_args(argv)
    try:
        if a.action=="dispatch":
            if len(a.args) not in (2,3):raise HotkeyError("Bad dispatch arguments")
            return dispatch(*a.args)
        if a.args:raise HotkeyError("Unexpected arguments")
        require_lua()
        if a.action=="probe":
            ident=invocation()
            status=protocol.request("status",timeout_seconds=.5)
            protocol.parse_status(status)
            print("PASS: marked scope and authenticated Rust status")
            print("Current invocation:",ident)
            print("To test dispatcher directly (toggles cue 4):")
            cmd=shlex.join([sys.executable,str(SCRIPT),"dispatch",ident,"cue:4"])
            print(cmd)
            print("To test the same command through Hyprland (toggles cue 4):")
            print(shlex.join(["hyprctl","eval",
                              "hl.dispatch(hl.dsp.exec_cmd("+lua_string(cmd)+"))"]))
            return 0
        if a.action=="recover":
            recover()
        elif a.action=="check":
            mapping=keymap.read_profile()
            issues=conflicts(mapping,bindings())
            if issues:raise HotkeyError("; ".join(issues))
            print("PASS: no detected key conflicts; no bindings installed")
        else:
            rows=[b for b in bindings()
                  if str(b.get("description","")).startswith(PREFIX)]
            print(f"Temporary CueWire registrations: {len(rows)}")
            for b in rows:
                print(b.get("description"),b.get("key"),"mask",b.get("modmask"))
        return 0
    except (HotkeyError,keymap.KeymapError,protocol.ConsoleError,OSError,RuntimeError) as exc:
        # Do not print keypress history; only configuration/command errors.
        print("REFUSED: "+str(exc),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
