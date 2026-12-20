#!/usr/bin/env python3
"""CueWire M7.1 compact operator TUI: six panels and focus-aware command dock.

Pure Python standard library. Demo/snapshot ONLY: NO PipeWire, sockets,
microphone/keyboard device access, engine startup, file logging or autostart.
Keyboard bytes are consumed only from this foreground TTY, never from evdev.
The exact Quendoris 420x420 mark is rasterized from the accepted SVG geometry.
When interactive, terminal raw/alternate-screen state is restored on exit.

Use:
    python3 tools/cuewire_tui.py --snapshot       # no TTY/devices needed
    python3 tools/cuewire_tui.py --demo           # interactive, TTY required
    python3 tools/cuewire_tui.py --demo --no-motion
    python3 tools/cuewire_tui.py --demo --mono
    python3 tools/cuewire_tui.py --live           # EXPLICIT real v0.1 controls
    python3 tools/cuewire_tui.py --live-check     # read-only diagnostic
"""
from __future__ import annotations

import argparse
import codecs
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
import math
import re
import os
import signal
import select
import shutil
import sys
import termios
import time
import tty
from typing import Iterable

# The optional workspace shares this exact module identity in CLI runs.
if __name__ == "__main__":
    sys.modules.setdefault("cuewire_tui", sys.modules[__name__])

# Source: quendoris/site/dist/assets/b-reference-mark.svg
# Unaltered original polygon, two rectangular eye holes, and the lower notch.
MARK_PATH = (
    "M 35 35 L 386 35 L 386 246 L 316 246 L 316 386 "
    "L 245 386 L 245 316 L 176 316 L 176 386 L 105 386 "
    "L 105 246 L 35 246 Z M 106 106 L 175 106 L 175 175 "
    "L 106 175 Z M 246 106 L 315 106 L 315 175 L 246 175 Z"
)
# Colors from the exact site's B reference CSS, not unrelated RGB decoration.
SITE_DARK = (20, 32, 36)       # #142024
SITE_FIELD = (32, 57, 64)      # #203940
SITE_SECOND = (51, 70, 72)     # #334648
SITE_PANEL = (26, 42, 46)      # #1a2a2e
SITE_ACCENT = (211, 224, 139) # #d3e08b
TEXT = (233, 240, 229)
MUTED = (155, 179, 170)
BORDER = (80, 104, 104)
WARN = (229, 185, 125)

NAMES = ("Runtime", "Devices", "Research", "Cue State", "Safety", "Audit / Checks")
MIN_WIDTH = 68
MIN_HEIGHT = 23
PANEL_GAP = 1
COLS = 3
ROWS = 2
FRAME_INTERVAL = .25 # 4 fps, restrained atmosphere; no timer thread
MAX_COMMAND = 96
MAX_FEED = 48


def blend(a: tuple[int,int,int], b: tuple[int,int,int], amount: float):
    amount = max(0.0, min(1.0, amount))
    return _mix_color(a,b,amount)


def _mix_color(a,b,amount):
    inv=1-amount
    return (round(a[0]*inv+b[0]*amount),round(a[1]*inv+b[1]*amount),
            round(a[2]*inv+b[2]*amount))


@lru_cache(maxsize=256)
def _panel_color(background,alpha):
    return blend(background,SITE_PANEL,alpha)


def mark_at(px: float, py: float) -> bool:
    """Exact even-odd fill of 420x420 Quendoris polygon (no approximation)."""
    if not (35 <= px < 386 and 35 <= py < 386):
        return False
    if py >= 246 and (105 > px or px >= 316):
        return False
    if py >= 316 and 176 <= px < 245:
        return False
    if 106 <= px < 175 and 106 <= py < 175:
        return False
    if 246 <= px < 315 and 106 <= py < 175:
        return False
    return True


def mark_at_screen(x: int, y: int, width: int, height: int) -> bool:
    """Place exact 420 SVG raster on the central atmospheric field."""
    mark_w = min(46, max(28, width * 2 // 5))
    mark_h = min(22, max(13, height * 3 // 5))
    left = (width-mark_w)//2
    top = (height-mark_h)//2
    if not (left <= x < left+mark_w and top <= y < top+mark_h):
        return False
    # Cell-centre sampling keeps both SVG eye openings and lower notch.
    px = ((x-left)+.5)*420/mark_w
    py = ((y-top)+.5)*420/mark_h
    return mark_at(px,py)


@lru_cache(maxsize=4)
def _mark(width,height):
    # Only the central 46 x 22 rectangle can intersect the polygon.
    left=max(0,(width-46)//2)
    top=max(0,(height-22)//2)
    return frozenset((x,y) for y in range(top,min(height,top+22))
                     for x in range(left,min(width,left+46))
                     if mark_at_screen(x,y,width,height))


def _field(nx,ny,phase,marked):
    wave=.5+.5*math.sin(phase+nx*2.3+ny*.9)
    background=_mix_color(SITE_DARK,SITE_FIELD,.17+.31*wave)
    glow=.10+.15*(.5+.5*math.sin(phase*.62-nx*3.3+ny*.7))
    background=_mix_color(background,SITE_SECOND,glow)
    return _mix_color(background,SITE_ACCENT,.13) if marked else background


def field_color(x: int, y: int, width: int, height: int, seconds: float):
    """Continuous dark gradient, finite, deterministic, gently animated."""
    return _field(x/max(1,width-1),y/max(1,height-1),seconds*(2*math.pi/79),
                  (x,y) in _mark(width,height))


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int
    def contains(self, x:int, y:int)->bool:
        return self.x<=x<self.x+self.w and self.y<=y<self.y+self.h


@dataclass(frozen=True)
class Layout:
    header: Rect
    panels: tuple[Rect,...]
    dock: Rect
    footer: Rect
    adequate: bool


def layout(width: int, height: int, expanded: bool = False) -> Layout:
    width, height = max(0,int(width)),max(0,int(height))
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        return Layout(Rect(0,0,width,min(2,height)),(),
                      Rect(0,max(0,height-2),width,min(1,height)),
                      Rect(0,max(0,height-1),width,min(1,height)),False)
    margin=2
    header=Rect(margin,1,width-2*margin,2)
    footer=Rect(margin,height-1,width-2*margin,1)
    dock_h = min(9,max(5,height//4)) if expanded else 1
    dock = Rect(margin,height-2-dock_h,width-2*margin,dock_h)
    region_y=4
    usable_h=dock.y-region_y-1
    # At min height, use 2 * 5 row panes plus 1 central gutter.
    row1=max(5,(usable_h-1)//2)
    row2=usable_h-1-row1
    if row2 < 5:
        return Layout(header,(),dock,footer,False)
    inner_w=width-2*margin
    col_w=(inner_w-2*PANEL_GAP)//COLS
    rem=inner_w-2*PANEL_GAP-col_w*COLS
    col_sizes=[col_w+(1 if i<rem else 0) for i in range(COLS)]
    xs=[margin]
    for i in range(1,COLS):
        xs.append(xs[-1]+col_sizes[i-1]+PANEL_GAP)
    rectangles=tuple(
        Rect(xs[col], region_y if row==0 else region_y+row1+1,
             col_sizes[col],row1 if row==0 else row2)
        for row in range(ROWS) for col in range(COLS))
    return Layout(header,rectangles,dock,footer,True)


@dataclass
class Model:
    mode: str = "DEMO"
    selected: int = 0
    focus: str = "window" # window or command
    command: str = ""
    active_cue: int | None = None
    waiting_quit: bool = False
    terminated: bool = False
    termination_reason: str | None = None
    termination_failure: str | None = None
    motion: bool = True
    mono: bool = False
    demo_keymap: dict[str,str] | None = None
    checks: tuple[str,...] = (
        "PASS / demo isolation",
        "PASS / no device access",
        "SKIP / socket ACL (offline)",
        "SKIP / live audio checks",
    )
    feed: list[str] = field(default_factory=lambda: [
        "M6-007: archived research reference",
        "M7.1: simulated operator console",
        "No physical device or socket opened",
    ])

    def fail_exit(self,reason:str)->None:
        self.termination_failure=reason
        self.terminated=True

    def add(self,message:str)->None:
        # Messages are internal status only, not key/text history, no file IO.
        self.feed.append(message[:96].replace("\x1b","?"))
        del self.feed[:-MAX_FEED]

    def execute(self, cmd: str) -> None:
        """No shell; no PipeWire; no remote socket; explicit fixed demo protocol."""
        entered=cmd.strip()
        self.command=""
        self.command_tail=0
        if self.waiting_quit:
            self.waiting_quit=False
            if entered=="CONFIRM":
                self.add("DEMO: shutdown confirmed")
                self.terminated=True
            else:
                self.add("DEMO: shutdown cancelled")
            return
        if entered in ("", "status"):
            self.add("Status: simulated engine OFFLINE")
        elif entered in ("help", "?"):
            self.add("Tab = windows / Enter = command / Esc = collapse")
            self.add("play 0..9 | stop | status | research | doctor | quit | exit")
            self.add("keys | keys cue:4 | bind cue:4 F8 | unbind cue:4 (demo)")
        elif entered=="keys" or entered.startswith(("keys ","bind ","unbind ")):
            keymap_command(self,entered,persistent=False)
        elif entered=="research":
            self.selected=2
            self.add("M6-007 frozen; not loaded into a live microphone")
        elif entered=="doctor":
            self.selected=5
            self.add("PASS demo isolation; PASS read-only memory state")
            self.add("SKIP hardware/socket/DSP tests (no runtime)")
        elif entered.startswith("toggle ") and len(entered)==8 and entered[7] in "0123456789":
            n=int(entered[7])
            self.active_cue=None if self.active_cue==n else n
            self.add("SIMULATED: cue toggled; no audio played")
        elif entered=="stop":
            self.active_cue=None
            self.add("SIMULATED: cue stopped; no audio played")
        elif entered.startswith("play ") and len(entered)==6 and entered[5] in "0123456789":
            self.active_cue=int(entered[5])
            self.add(f"SIMULATED: cue {self.active_cue}; no audio played")
        elif entered=="exit":
            self.add("Console exit requested; no engine touched")
            self.terminated=True
        elif entered=="quit":
            self.waiting_quit=True
            self.add("Type CONFIRM to exit demo, or anything else to cancel")
        else:
            self.add("REFUSED: unrecognized command; see help")


def keymap_command(model: Model, command: str, persistent: bool) -> bool:
    """Inspect/stage explicitly typed keymap names, never capture key events.

    This does NOT call hyprctl, change a live bind, reload Hyprland, send
    audio commands or claim an assignment is already active.
    """
    if not (command=="keys" or command.startswith(("keys ","bind ","unbind "))):
        return False
    import cuewire_keymap as keymap
    try:
        mapping=(keymap.read_profile() if persistent else
                 (model.demo_keymap if model.demo_keymap is not None else keymap.defaults()))
        if command.startswith("keys "):
            target=command.partition(" ")[2].strip()
            if target not in keymap.ACTIONS:
                model.add("REFUSED: keys cue:4 | keys stop")
                return True
            model.selected=4
            model.add(f"KEY {target} -> {mapping.get(target,'unassigned')}")
            model.add("LOCAL setting / no compositor change verified")
            return True
        if command=="keys":
            model.selected=4
            for group in (range(0,5),range(5,10)):
                model.add("KEYS "+", ".join(
                    f"{n}:{mapping.get(f'cue:{n}','—')}" for n in group))
            model.add("STOP "+mapping.get("stop","—")+
                      " | PANIC SUPER+C (fixed)")
            model.add("LOCAL PROFILE / not proof binds are applied")
            return True
        fields=command.split(maxsplit=2)
        if (len(fields)==3 and fields[0]=="bind"
                and fields[1] in keymap.ACTIONS):
            updated=dict(mapping)
            updated[fields[1]]=keymap.parse_key(fields[2])
            updated=keymap.validate(updated)
            action=fields[1]
            summary=f"{action} -> {updated[action]}"
        elif (len(fields)==2 and fields[0]=="unbind"
              and fields[1] in keymap.ACTIONS):
            updated=dict(mapping)
            updated.pop(fields[1],None)
            updated=keymap.validate(updated)
            summary=f"{fields[1]} unassigned"
        else:
            model.add("REFUSED: bind cue:4 F8 | unbind cue:4 | keys")
            return True
        if persistent:
            keymap.save_profile(updated)
        else:
            model.demo_keymap=updated
        model.selected=4
        model.add(("STAGED local: " if persistent else "DEMO memory: ")+summary)
        if persistent:
            if getattr(model,"managed",False) or any(v.endswith(" x2") for v in updated.values()):
                model.add("NOT ACTIVE: restart managed --hotkeys session")
            else:
                model.add("NOT ACTIVE: keymap check + compile; manual Lua reload")
        else:
            model.add("DEMO ONLY: no profile/config/device changed")
    except keymap.KeymapError as exc:
        model.add("REFUSED KEYMAP: "+str(exc)[:72])
    return True


class LiveModel(Model):
    """Presentation state of an EXPLICITLY selected existing-engine session.

    No audio nodes are created here. All connection status is re-read from the
    server on every refresh; never reuse a stale online result.
    """
    def __init__(self, motion: bool = True, mono: bool = False,
                 managed: bool = False):
        super().__init__(mode="LIVE", motion=motion, mono=mono,
                         checks=("SKIP / socket unchecked",
                                 "SKIP / protocol unchecked",
                                 "SKIP / graph not checked",
                                 "SKIP / live DSP not wired"),
                         feed=["M7.2: existing CueWire v0.1 control only",
                               "No audio graph or defaults changed by UI"])
        import cuewire_tui_live as backend
        self.backend = backend
        self.managed = managed
        self.dsp_backend = ""
        self.report = backend.LiveReport(False, "not yet checked")
        self.graph_checks: tuple = ()
        self.graph_checked_at = 0.0
        self.graph_identity: tuple | None = None
        self.graph_summary = "SKIP / graph (run doctor)"
        self.last_refresh = 0.0

    def refresh(self, announce: bool = False) -> None:
        was_online = self.report.connected
        self.report = self.backend.read_live()
        self.last_refresh = time.monotonic()
        identity = (
            self.report.mic, self.report.monitor,
            self.report.virtual_source, self.report.mix_input,
        )
        valid_audit = bool(
            self.report.connected and was_online and self.graph_checks
            and identity == self.graph_identity
            and self.last_refresh - self.graph_checked_at < 20.0
        )
        if not valid_audit:
            self.graph_checks = ()
            self.graph_summary = "SKIP / graph (run doctor)"
            self.graph_identity = None
        self.checks = (
            f"{self.report.socket_acl} / socket ACL 0600",
            f"{self.report.protocol} / control v0.1",
            self.graph_summary,
            "SKIP / M6 DSP + latency",
        )
        if announce or was_online != self.report.connected:
            if self.report.connected:
                self.add("LIVE: control socket responded; F input" if self.report.mic=="cuewire-m91-e-source" else "LIVE: control socket responded; DSP remains offline")
            else:
                self.add("OFFLINE: " + self.backend.short(self.report.message, 74))
        if self.managed and was_online and not self.report.connected:
            self.add("MANAGED: engine lost; ending whole owned session")
            self.fail_exit("control connection lost: "+self.backend.short(self.report.message,180))

    def execute(self, cmd: str) -> None:
        """Fail-closed real remote actions, NEVER simulate successful playback."""
        entered = cmd.strip()
        self.command = ""
        if self.waiting_quit:
            self.waiting_quit = False
            if entered != "CONFIRM":
                self.add("LIVE: shutdown cancelled; runtime unchanged")
                return
            # Fresh connection check right before the destructive command.
            self.refresh()
            if not self.report.connected:
                self.add("REFUSED: disconnected; cannot send quit")
                return
            try:
                self.backend.send_live("quit")
            except self.backend.protocol.ConsoleError as exc:
                self.refresh()
                self.add("ERROR quit: " + self.backend.short(exc, 62))
                return
            self.add("LIVE: engine acknowledged quit; process cleanup not verified")
            self.termination_reason = "quit"
            self.terminated = True
            return
        if entered in ("", "status"):
            self.refresh(announce=True)
        elif entered in ("help", "?"):
            self.add("TAB/ARROWS panels | ENTER command | ESC collapse")
            self.add("status | doctor | play 0..9 | stop | research | quit | exit")
            self.add("keys | keys cue:4 | bind cue:4 F8 | unbind cue:4 (STAGED)")
        elif entered=="keys" or entered.startswith(("keys ","bind ","unbind ")):
            keymap_command(self,entered,persistent=True)
        elif entered == "research":
            self.selected = 2
            self.add("M6-007 ACCEPTED OFFLINE; NOT ENABLED in live CueWire")
        elif entered == "doctor":
            self.selected = 5
            self.refresh()
            audit = self.backend.doctor(self.report)
            self.graph_checks = audit
            for check in audit:
                self.add(f"{check.result} / {check.name}: {check.detail}")
            # Summarize after a full audit. A missing graph is NOT success.
            graph = [x for x in audit if x.name not in (
                "same-user socket 0600", "CueWire v0.1 protocol",
                "live M6 / latency")]
            failures = sum(x.result == "FAIL" for x in graph)
            passed = sum(x.result == "PASS" for x in graph)
            if failures:
                graph_summary = f"FAIL / graph ({failures} errors)"
            elif passed == 4:
                graph_summary = "PASS / 4 nodes registered"
            else:
                graph_summary = "SKIP / graph incomplete"
            self.graph_summary = graph_summary
            self.graph_identity = (
                self.report.mic, self.report.monitor,
                self.report.virtual_source, self.report.mix_input,
            )
            self.graph_checked_at = time.monotonic()
            self.checks = (
                f"{self.report.socket_acl} / socket ACL 0600",
                f"{self.report.protocol} / control v0.1",
                self.graph_summary,
                "SKIP / audio/DSP/latency",
            )
        elif entered == "exit":
            self.add("MANAGED: session ending; engine cleanup follows"
                     if self.managed else
                     "LIVE: operator console closing; engine left running")
            if not self.terminated:
                self.termination_reason = "exit"
            self.terminated = True
        elif entered == "quit":
            self.refresh()
            if not self.report.connected:
                self.add("REFUSED: CueWire is offline; quit not sent")
            else:
                self.waiting_quit = True
                self.add("LIVE SHUTDOWN: type CONFIRM to stop owned CueWire")
        elif (entered.startswith("play ") and len(entered) == 6
              and entered[5] in "0123456789") or (
                  entered.startswith("toggle ") and len(entered)==8
                  and entered[7] in "0123456789") or entered == "stop":
            # This controls an existing engine only; it doesn't start one.
            self.refresh()
            if not self.report.connected:
                self.add("REFUSED: CueWire not connected; no audio command sent")
                return
            try:
                response = self.backend.send_live(entered)
            except self.backend.protocol.ConsoleError as exc:
                self.refresh()
                self.add("ERROR: " + self.backend.short(exc, 72))
                return
            self.add("LIVE ACK: " + self.backend.short(response, 74))
            self.refresh()
        else:
            self.add("REFUSED: unknown or unsupported LIVE command")


def panel_lines(model: Model, name: str) -> list[str]:
    if isinstance(model, LiveModel):
        r = model.report
        if name == "Runtime":
            acoustic=r.connected and r.mic=="cuewire-m91-e-source"
            mode="OFFLINE" if not r.connected else "LIVE / F" if acoustic else "LIVE / RAW"
            dsp=(model.dsp_backend or "F input") if acoustic else "off" if r.connected else "unknown"
            return [
                "Mode      "+mode,
                "Engine    " + ("responding" if r.connected else "OFFLINE"),
                "Socket    " + r.socket_acl,
                "DSP       "+dsp,
            ]
        if name == "Devices":
            return [
                "Mic       " + (r.mic if r.connected else "unknown"),
                "Monitor   " + (r.monitor if r.connected else "unknown"),
                "Virtual   " + (r.virtual_source if r.connected else "unknown"),
                "Mix       " + (r.mix_input if r.connected else "unknown"),
            ]
        if name == "Research":
            return ["M4        offline", "M5        research",
                    "M6-007    ACCEPTED", "M7        live controls"]
        if name == "Cue State":
            return [
                "Active    " + (r.active_cue if r.connected else "unknown"),
                "Playback  " + ("reported" if r.connected else "unverified"),
                "Output    not confirmed",
                "Gain      not measured",
            ]
        if name == "Safety":
            return [
                "Launch      managed" if model.managed else "UI startup  no",
                "Socket ACL  " + r.socket_acl,
                "Default set no (UI)",
                "Cleanup    untested",
            ]
        if name == "Audit / Checks":
            return list(model.checks)
        raise ValueError("Unknown Live panel")
    if name=="Runtime":
        return ["Mode      DEMO / OFFLINE",
                "Engine    not started",
                "Socket    not contacted",
                "DSP       not loaded"]
    if name=="Devices":
        return ["Mic       no device",
                "Monitor   no device",
                "Virtual   not created",
                "Routing   unchanged"]
    if name=="Research":
        return ["M4        offline",
                "M5        research",
                "M6-007    ACCEPTED",
                "M7        UI prototype"]
    if name=="Cue State":
        return ["Active    "+("none" if model.active_cue is None else str(model.active_cue)),
                "Playback  simulated",
                "Output    no sound",
                "Gain      not measured"]
    if name=="Safety":
        return ["Autostart no",
                "Daemon    no",
                "Key log   no",
                "Defaults  untouched"]
    if name=="Audit / Checks":
        return list(model.checks)
    raise ValueError("Unknown panel")


def safe_cell_char(ch:str)->str:
    # Keep one terminal column per Canvas cell. Cyrillic and other
    # ordinary narrow printable letters are preserved, never controls.
    if not ch.isprintable() or unicodedata.category(ch).startswith("M") or unicodedata.east_asian_width(ch) in ("W","F"):
        return "?"
    return ch

def terminal_text(value:object)->str:
    return "".join(safe_cell_char(ch) for ch in str(value))

def crop(s: str, width: int) -> str:
    return terminal_text(s)[:max(0,width)]


@dataclass
class Cell:
    char: str = " "
    fg: tuple[int,int,int] = TEXT
    bg: tuple[int,int,int] = SITE_DARK
    bold: bool = False
    cursor: bool = False


class Canvas:
    def __init__(self,width:int,height:int,seconds:float):
        self.width=width
        self.height=height
        phase=seconds*(2*math.pi/79)
        nx=[x/max(1,width-1) for x in range(width)]
        mark=_mark(width,height)
        self.cells=[]
        for y in range(height):
            ny=y/max(1,height-1)
            self.cells.append([Cell(bg=_field(u,ny,phase,(x,y) in mark))
                               for x,u in enumerate(nx)])
        for x,y in mark:
            cell=self.cells[y][x]
            cell.char="·"
            cell.fg=blend(cell.bg,SITE_ACCENT,.23)

    def cell(self,x:int,y:int,char:str=" ",fg=TEXT,bg=None,bold=False):
        if 0<=x<self.width and 0<=y<self.height:
            target=self.cells[y][x]
            target.char=char
            target.fg=fg
            target.bold=bold
            target.cursor=False
            if bg is not None:
                target.bg=bg

    def write(self,x:int,y:int,value:str,fg=TEXT,bold=False,maxlen:int|None=None):
        length=self.width-x if maxlen is None else maxlen
        for i,char in enumerate(value[:max(0,length)]):
            char=safe_cell_char(char)
            self.cell(x+i,y,char,fg,bold=bold)

    def rect(self,r:Rect,focused:bool=False,fill_alpha:float=.74):
        if r.w<2 or r.h<2:return
        edge=SITE_ACCENT if focused else BORDER
        for yy in range(r.y,r.y+r.h):
            for xx in range(r.x,r.x+r.w):
                if 0<=xx<self.width and 0<=yy<self.height:
                    b=self.cells[yy][xx].bg
                    self.cells[yy][xx].bg=_panel_color(b,fill_alpha)
        for xx in range(r.x+1,r.x+r.w-1):
            self.cell(xx,r.y,"─",edge)
            self.cell(xx,r.y+r.h-1,"─",edge)
        for yy in range(r.y+1,r.y+r.h-1):
            self.cell(r.x,yy,"│",edge)
            self.cell(r.x+r.w-1,yy,"│",edge)
        for xx,yy,c in (
            (r.x,r.y,"╭"),(r.x+r.w-1,r.y,"╮"),
            (r.x,r.y+r.h-1,"╰"),(r.x+r.w-1,r.y+r.h-1,"╯")):
            self.cell(xx,yy,c,edge)

    def plain(self)->str:
        return "\n".join("".join(c.char for c in row) for row in self.cells)

    def mark_cursor(self,x:int,y:int):
        if 0<=x<self.width and 0<=y<self.height:
            self.cells[y][x].cursor=True

    def mono_ansi(self)->str:
        out=[]
        for i,row in enumerate(self.cells):
            out.append(f"\x1b[{i+1};1H")
            for cell in row:
                out.append("\x1b[7m"+cell.char+"\x1b[27m" if cell.cursor else cell.char)
        return "".join(out)

    def ansi(self)->str:
        out=["\x1b[H"]
        for row_number,row in enumerate(self.cells):
            out.append(f"\x1b[{row_number+1};1H")
            prev=None
            for cell in row:
                key=(cell.fg,cell.bg,cell.bold,cell.cursor)
                if key!=prev:
                    fg,bg,bold,cursor=key
                    out.append(
                        f"\x1b[{'1' if bold else '22'};{'7' if cursor else '27'};"
                        f"38;2;{fg[0]};{fg[1]};{fg[2]};"
                        f"48;2;{bg[0]};{bg[1]};{bg[2]}m")
                    prev=key
                out.append(cell.char)
            out.append("\x1b[0m")
        return "".join(out)+"\x1b[0m"


def paint(model:Model,width:int,height:int,seconds:float=0.0,*,workspace_nav=False)->tuple[Canvas,Layout]:
    result=Canvas(width,height, seconds if model.motion else 0.0)
    geometry=layout(width,height,model.focus=="command")
    if not geometry.adequate:
        result.write(1,1,"CueWire M7.1",SITE_ACCENT,bold=True)
        result.write(1,2,"terminal too small",WARN)
        result.write(1,3,f"Minimum {MIN_WIDTH}x{MIN_HEIGHT}; resize or Ctrl+C",MUTED)
        return result,geometry
    result.write(2,1,"QUENDORIS   /   CUEWIRE  M7.1",SITE_ACCENT,True)
    acoustic=isinstance(model,LiveModel) and model.report.connected and model.report.mic=="cuewire-m91-e-source"
    mode=f"[ {model.mode} / "+("F INPUT" if acoustic else "NO LIVE DSP")+" ]"
    result.write(max(2,width-len(mode)-3),1,mode,MUTED)
    result.write(2,2,"COMPACT OPERATOR  •  TAB NAVIGATION  •  M6 RESEARCH FROZEN",MUTED)
    for index,frame in enumerate(geometry.panels):
        is_focused=model.focus=="window" and model.selected==index
        result.rect(frame,is_focused)
        title=f" {index+1:02d} / {NAMES[index]} "
        result.write(frame.x+2,frame.y,title,SITE_ACCENT if is_focused else TEXT,
                     True,maxlen=frame.w-4)
        rows=panel_lines(model,NAMES[index])
        # If the terminal is tight, leave at least a one-line breathing gap.
        for j,value in enumerate(rows[:max(0,frame.h-3)]):
            fg=SITE_ACCENT if ("ACCEPTED" in value or "PASS" in value) else (
                WARN if "SKIP" in value else MUTED)
            result.write(frame.x+2,frame.y+2+j,
                         crop(value,frame.w-4),fg,maxlen=frame.w-4)
    dock=geometry.dock
    if model.focus=="command":
        result.rect(dock,True,fill_alpha=.86)
        result.write(dock.x+2,dock.y," COMMAND / EXPANDED ",SITE_ACCENT,True)
        rows=model.feed[-max(0,dock.h-4):]
        for i,msg in enumerate(rows):
            result.write(dock.x+2,dock.y+2+i,crop(msg,dock.w-4),MUTED)
        prompt="confirm> " if model.waiting_quit else "cuewire> "
        # The caret is a style on a cell, not a character inserted into
        # the command. Keep the insertion point visible in long commands.
        x,y=dock.x+2,dock.y+dock.h-2
        width_available=dock.w-4
        line=terminal_text(prompt+model.command)
        position=len(prompt)+len(model.command)-min(len(model.command),getattr(model,"command_tail",0))
        start=max(0,position-width_available+1)
        result.write(x,y," "*width_available,SITE_ACCENT)
        result.write(x,y,line[start:start+width_available],SITE_ACCENT)
        result.mark_cursor(x+position-start,y)
    else:
        # Exactly one line when the command dock does not own focus.
        dock_fill=blend(SITE_DARK,SITE_PANEL,.82)
        for xx in range(dock.x,dock.x+dock.w):
            result.cell(xx,dock.y," ",bg=dock_fill)
        short=crop(model.feed[-1] if model.feed else "ready",dock.w-29)
        result.write(dock.x+1,dock.y,"cuewire>  ",SITE_ACCENT,True)
        result.write(dock.x+11,dock.y,short,MUTED)
        result.write(max(dock.x+16,dock.x+dock.w-19),dock.y,
                     "[ Enter to expand ]",SITE_ACCENT)
    foot=("TAB/ARROWS panels   ENTER command   ESC collapse   CTRL+C end session"
          if isinstance(model,LiveModel) and model.managed else
          "TAB/ARROWS windows   ENTER command   ESC collapse   CTRL+C close")
    if workspace_nav:
        foot="TAB/CLICK tabs  ARROWS local  ENTER command  ESC back  CTRL+C exit"
    result.write(2,geometry.footer.y,crop(foot,width-4),MUTED)
    return result,geometry


def focus_index(index:int, direction:str)->int:
    if direction=="tab":return (index+1)%6
    if direction=="backtab":return (index-1)%6
    row,col=divmod(index,3)
    if direction=="left":return row*3+(col-1)%3
    if direction=="right":return row*3+(col+1)%3
    if direction=="up":return (row-1)%2*3+col
    if direction=="down":return (row+1)%2*3+col
    return index


def apply_key(model:Model,key:str)->None:
    """Deterministic focus/command state machine; no OS or device effects."""
    if model.terminated:return
    if key in ("CTRL_C","CTRL_D"):
        model.termination_reason="ctrl-c" if key=="CTRL_C" else "ctrl-d"
        model.terminated=True
        return
    if key in ("TAB","BACKTAB","UP","DOWN","LEFT","RIGHT"):
        if model.focus=="command":
            if key=="LEFT":model.command_tail=min(len(model.command),getattr(model,"command_tail",0)+1)
            elif key=="RIGHT":model.command_tail=max(0,getattr(model,"command_tail",0)-1)
            if key in ("TAB","BACKTAB"):
                model.focus="window"
                model.command="";model.command_tail=0
                if model.waiting_quit:
                    model.waiting_quit=False
                    model.add("Shutdown confirmation cancelled")
            return
        model.selected=focus_index(model.selected,
                                   "tab" if key=="TAB"
                                   else "backtab" if key=="BACKTAB"
                                   else key.lower())
        return
    if key=="ESC":
        model.focus="window"
        model.command="";model.command_tail=0
        if model.waiting_quit:
            model.waiting_quit=False
            model.add("Shutdown confirmation cancelled")
        return
    if model.focus=="window":
        if key in ("ENTER", ":", "/"):
            model.focus="command"
            model.command="";model.command_tail=0
        return
    tail=min(len(model.command),getattr(model,"command_tail",0))
    pos=len(model.command)-tail
    if key=="ENTER":
        model.command_tail=0
        model.execute(model.command)
    elif key=="BACKSPACE":
        if pos:model.command=model.command[:pos-1]+model.command[pos:]
    elif key=="CTRL_U":
        model.command="";model.command_tail=0
    elif len(key)==1 and key.isprintable() and len(model.command)<MAX_COMMAND:
        model.command=model.command[:pos]+key+model.command[pos:]


class KeyReader:
    """Small CSI parser; reads ONLY characters typed to this terminal."""
    def __init__(self):
        self.sequence=bytearray()
        self.utf8=codecs.getincrementaldecoder("utf-8")(errors="replace")
    def feed(self, data:bytes)->list[str]:
        results=[]
        for byte in data:
            if byte in (3,4):
                self.utf8.reset()
                self.sequence.clear()
                results.append("CTRL_C" if byte==3 else "CTRL_D")
                continue
            if self.sequence:
                self.sequence.append(byte)
                seq=bytes(self.sequence)
                if seq.startswith(b"\x1b[<"):
                    match=re.fullmatch(rb"\x1b\[<([0-9]{1,3});([0-9]{1,5});([0-9]{1,5})([Mm])",seq)
                    if match:
                        button,x,y=map(int,match.groups()[:3])
                        if match[4]==b"M" and 1<=x<=10000 and 1<=y<=10000:
                            results.append(f"MOUSE:{button}:{x-1}:{y-1}")
                        self.sequence.clear()
                    elif len(seq)>32 or seq[-1] not in b"0123456789;<":
                        self.sequence.clear()
                    continue
                mapping={
                    b"\x1b[A":"UP",b"\x1b[B":"DOWN",
                    b"\x1b[C":"RIGHT",b"\x1b[D":"LEFT",
                    b"\x1bOA":"UP",b"\x1bOB":"DOWN",
                    b"\x1bOC":"RIGHT",b"\x1bOD":"LEFT",
                    b"\x1b[1;2A":"UP",b"\x1b[1;2B":"DOWN",
                    b"\x1b[1;2C":"RIGHT",b"\x1b[1;2D":"LEFT",
                    b"\x1bOP":"F1",b"\x1bOQ":"F2",b"\x1bOR":"F3",b"\x1bOS":"F4",
                    b"\x1b[15~":"F5",b"\x1b[17~":"F6",b"\x1b[18~":"F7",b"\x1b[19~":"F8",
                    b"\x1b[20~":"F9",b"\x1b[21~":"F10",b"\x1b[23~":"F11",b"\x1b[24~":"F12",
                    b"\x1b[3~":"DELETE",
                    b"\x1b[Z":"BACKTAB",b"\x1bOa":"UP",
                    b"\x1bOb":"DOWN",b"\x1bOc":"RIGHT",b"\x1bOd":"LEFT",
                }
                if seq in mapping:
                    results.append(mapping[seq]);self.sequence.clear()
                elif len(seq)>8 or not (
                    seq==b"\x1b" or
                    seq.startswith(b"\x1b[") or
                    seq.startswith(b"\x1bO")
                ):
                    results.append("ESC");self.sequence.clear()
                continue
            if byte<32 or byte==127:
                self.utf8.reset()
            if byte==27:
                self.sequence.append(byte)
            elif byte in (10,13):results.append("ENTER")
            elif byte==9:results.append("TAB")
            elif byte in (127,8):results.append("BACKSPACE")
            elif byte==3:results.append("CTRL_C")
            elif byte==4:results.append("CTRL_D")
            elif byte==21:results.append("CTRL_U")
            elif byte>=32:
                results.extend(ch for ch in self.utf8.decode(bytes((byte,)),final=False)
                               if ch.isprintable() and ch!="\ufffd")
        return results
    def flush_esc(self)->list[str]:
        if bytes(self.sequence).startswith(b"\x1b[<"):
            self.sequence.clear()
            return []
        if bytes(self.sequence)==b"\x1b":
            self.sequence.clear()
            return ["ESC"]
        return []


class TerminalSession:
    """Restore exact original TTY mode/visibility in the finally block."""
    def __init__(self,stream=None,output=None):
        self.input=sys.stdin if stream is None else stream
        self.output=sys.stdout if output is None else output
        self.previous=None
        self.mouse_enabled=False
    def mouse(self,enabled:bool):
        if enabled==self.mouse_enabled:return
        self.mouse_enabled=enabled
        self.output.write("\x1b[?1000h\x1b[?1006h" if enabled else "\x1b[?1006l\x1b[?1000l")
        self.output.flush()
    def __enter__(self):
        if not self.input.isatty() or not self.output.isatty():
            raise RuntimeError("M7.1 animated TUI requires an interactive terminal")
        fd=self.input.fileno()
        self.previous=termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            self.output.write("\x1b[?1049h\x1b[?25l\x1b[0m")
            self.output.flush()
        except BaseException:
            termios.tcsetattr(fd,termios.TCSADRAIN,self.previous)
            raise
        return self
    def __exit__(self,exc_type,exc,tb):
        if self.previous is not None:
            try:termios.tcsetattr(self.input.fileno(),termios.TCSADRAIN,self.previous)
            finally:
                self.mouse(False)
                self.output.write("\x1b[0m\x1b[?25h\x1b[?1049l")
                self.output.flush()


def run_demo(no_motion:bool=False,mono:bool=False,live:bool=False,
             managed:bool=False,workspace:bool=False,
             cues:tuple[str,...]=(),workspace_tab:int=0,engine_alive=None,
             restore_state:bool=False,initial_folder=None,auto_import=False,
             library_watch=None,rejected=(),deferred=None,dsp_backend="")->int:
    if managed and not live:
        raise ValueError("Managed UI requires real authenticated live backend")
    state=LiveModel(motion=not no_motion,mono=mono,
                    managed=managed) if live else Model(
        motion=not no_motion,mono=mono)
    if live:
        if managed:state.dsp_backend=dsp_backend
        state.refresh(announce=True)
        if managed and not state.report.connected:
            raise RuntimeError("Managed engine disappeared before TUI started")
    work=None
    if workspace:
        from cuewire_workspace import Workspace
        work=Workspace(state,cues)
        if restore_state:
            try:work.restore_state(initial_folder,auto_import=auto_import,watch=library_watch,rejected=rejected,deferred=deferred)
            except (ValueError,OSError,RuntimeError) as exc:
                work.close_library()
                raise RuntimeError("Saved CueWire state could not be restored: "+str(exc)) from exc
        work.switch(workspace_tab)
    timing_start=None
    if managed and restore_state:
        import cuewire_crash as crash
        start=os.environ.get("CUEWIRE_START_NS","")
        if start.isdecimal() and len(start)<=20 and 0<int(start)<=time.monotonic_ns():
            timing_start=int(start)
            crash.event("workspace-ready",elapsed_ms=(time.monotonic_ns()-timing_start)//1_000_000)
    reader=KeyReader()
    last_key=time.monotonic()
    last_frame=0.0
    last_size=None
    # Explicit, session-only publication capture. Never capture the desktop.
    capture_dir=os.environ.get("CUEWIRE_CAPTURE_DIR")
    capture_frame=None
    # Normal termination, Ctrl+C in the raw TTY, SIGTERM and SIGHUP
    # all restore the terminal. SIGKILL is inherently uncatchable.
    received_signal=None
    def end_from_signal(signum,_frame):
        nonlocal received_signal
        received_signal=signum
        raise KeyboardInterrupt
    prior={}
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        prior[sig]=signal.getsignal(sig)
        signal.signal(sig,end_from_signal)
    try:
        entering=time.monotonic_ns()
        with TerminalSession() as terminal:
            entered=time.monotonic_ns()
            first=True
            while not state.terminated:
                terminal.mouse(work is not None)
                if engine_alive is not None and not engine_alive():
                    raise RuntimeError("Managed PCM engine exited; closing UI")
                now=time.monotonic()
                # The workspace's NumPad reflects the real server state,
                # including global hotkeys, without observing keyboard events.
                # Faster polling only in the Mixer; no compositor polling.
                poll_interval=.5 if work is not None and work.tab==4 else 3.0
                if (not first and live and not state.waiting_quit
                        and now-state.last_refresh>=poll_interval):
                    state.refresh()
                    last_frame=0.0
                if state.terminated:break
                if not first and work is not None and work.tick(now):
                    last_frame=0.0
                if state.terminated:break
                w,h=shutil.get_terminal_size((100,32))
                if (w,h)!=last_size:
                    sys.stdout.write("\x1b[2J")
                    last_size=(w,h)
                    last_frame=0.0
                if first or now-last_frame >= (FRAME_INTERVAL if state.motion else 5):
                    rendering=time.monotonic_ns()
                    if work is None:
                        canvas,_=paint(state,w,h,now)
                    else:
                        from cuewire_workspace import paint as paint_workspace
                        canvas,_=paint_workspace(work,w,h,now)
                    frame_text=canvas.mono_ansi() if mono else canvas.ansi()
                    writing=time.monotonic_ns()
                    sys.stdout.write(frame_text)
                    sys.stdout.flush()
                    last_frame=now
                    if first and timing_start is not None:
                        flushed=time.monotonic_ns()
                        crash.first_frame(timing_start,flushed,
                            tty_ms=(entered-entering)//1_000_000,
                            render_ms=(writing-rendering)//1_000_000,
                            write_ms=(flushed-writing)//1_000_000)
                        state.add(f"First frame {(flushed-timing_start)//1_000_000} ms"
                                  + (f" · {len(work.auto_queue)} queued" if work and work.auto_queue else ""))
                        last_frame=0.0
                    first=False
                    if capture_dir and not mono:
                        capture_frame=(canvas,work.tab if work is not None else None)
                stdin=sys.stdin.fileno()
                watch_fd=work.watch.fd if work is not None and work.watch is not None else None
                inputs=[stdin] if watch_fd is None else [stdin,watch_fd]
                ready,_,_=select.select(inputs,[],[],.045)
                if watch_fd in ready:
                    work.read_library_events()
                    last_frame=0.0
                if stdin in ready:
                    data=os.read(sys.stdin.fileno(),256)
                    if not data:
                        if managed:raise RuntimeError("Managed terminal EOF without explicit stop")
                        break
                    for key in reader.feed(data):
                        if key=="F12" and capture_dir and not mono:
                            if capture_frame is not None:
                                try:
                                    from cuewire_capture import capture_canvas
                                    frame,tab=capture_frame
                                    saved=capture_canvas(frame,capture_dir,live=live,tab=tab)
                                    state.add("PNG saved: "+saved.name)
                                except (OSError,ValueError,RuntimeError,ImportError) as exc:
                                    state.add("CAPTURE FAILED: "+str(exc)[:100])
                            last_key=now
                            continue
                        if work is None:
                            if not key.startswith("MOUSE:"):apply_key(state,key)
                        else:work.handle(key)
                        last_key=now
                    last_frame=0.0
                elif now-last_key>=.06:
                    for key in reader.flush_esc():
                        if work is None:apply_key(state,key)
                        else:work.handle(key)
                        last_key=now
                        last_frame=0.0
    except KeyboardInterrupt:
        if managed:
            if received_signal != signal.SIGINT:
                raise RuntimeError(f"Managed TUI interrupted by signal {received_signal} without stop")
            import cuewire_crash as crash
            crash.stop("sigint")
        return 130
    finally:
        try:
            if work is not None:
                work.close_library()
                work.close_meters()
        finally:
            for sig,previous in prior.items():
                signal.signal(sig,previous)
    if managed:
        if state.termination_reason is None or state.termination_failure is not None:
            raise RuntimeError("Managed UI terminated without explicit operator exit: "+
                               (state.termination_failure or "unknown"))
        import cuewire_crash as crash
        crash.stop(state.termination_reason)
    return 0


def main(argv:Iterable[str]|None=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo",action="store_true",
                      help="isolated interactive simulator, no device/socket access")
    mode.add_argument("--snapshot",action="store_true",
                      help="static uncolored demo snapshot, no TTY required")
    mode.add_argument("--live",action="store_true",
                      help="EXPLICIT existing-engine control only; never starts CueWire")
    mode.add_argument("--live-check",action="store_true",
                      help="read-only socket and PipeWire node audit; no TTY required")
    parser.add_argument("--no-motion",action="store_true",
                        help="freeze gradient for reduced motion")
    parser.add_argument("--mono",action="store_true",
                        help="no truecolor, retain compact window navigation")
    parser.add_argument("--workspace",action="store_true",
                        help="opt-in M7.5 tabbed workspace")
    parser.add_argument("--workspace-tab",choices=("Overview","Devices","Bindings","Library","Mixer","Diagnostics"),default="Overview")
    a=parser.parse_args(argv)
    tab_index=("Overview","Devices","Bindings","Library","Mixer","Diagnostics").index(a.workspace_tab)
    if a.snapshot:
        state=Model(motion=False)
        if a.workspace:
            from cuewire_workspace import Workspace,paint as paint_workspace
            work=Workspace(state)
            work.switch(tab_index)
            canvas,_=paint_workspace(work,100,32)
        else:
            canvas,_=paint(state,100,32)
        print(canvas.plain())
        return 0
    if a.live_check:
        import cuewire_tui_live as backend
        snapshot = backend.read_live()
        checks = backend.doctor(snapshot)
        print("CueWire M7.2 / read-only live diagnostic")
        for check in checks:
            print(f"{check.result:4} {check.name}: {check.detail}")
        # Report FAIL if any actual required live check fails OR is skipped;
        # offline M6/latency checks are expected SKIP and not a false PASS.
        required = [check for check in checks
                    if check.name != "live M6 / latency"]
        return 0 if snapshot.connected and all(
            check.result == "PASS" for check in required) else 2
    no_color=bool(os.environ.get("NO_COLOR"))
    mono=a.mono or no_color or os.environ.get("TERM")=="dumb"
    try:
        if a.workspace:
            return run_demo(a.no_motion or mono,mono,live=a.live,
                            workspace=True,workspace_tab=tab_index)
        if a.live:
            return run_demo(a.no_motion or mono,mono,live=True)
        return run_demo(a.no_motion or mono,mono)
    except (OSError,RuntimeError) as exc:
        print(f"cuewire-tui: {exc}",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
