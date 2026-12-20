//! One foreground owner of all CueWire PipeWire nodes and cue players.
mod pcm_live;
mod loudness_live;
use cuewire::{
    bridge_command, cue_command, mix_name, parse, parse_control,
    socket_path, source_name, voice_command, Action, CommandSpec, Config, Control, HELP
};
use std::env;
use std::fs;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::os::unix::process::CommandExt;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::PathBuf;
use std::process::{self, Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread;
use std::time::{Duration, Instant};

static INTERRUPTED: AtomicBool = AtomicBool::new(false);

extern "C" fn stop_signal(_: i32) {
    INTERRUPTED.store(true, Ordering::SeqCst);
}

unsafe extern "C" {
    fn signal(number: i32, callback: extern "C" fn(i32)) -> usize;
}

fn register_signals() {
    // Linux SIGINT=2, SIGTERM=15. The handler only sets an atomic flag.
    unsafe {
        signal(2, stop_signal);
        signal(15, stop_signal);
    }
}

fn spawn(spec: &CommandSpec) -> io::Result<Child> {
    Command::new(spec.program)
        .args(&spec.args)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::inherit())
        .spawn()
}

fn check_tool(name: &str) -> bool {
    Command::new(name)
        .arg("--help")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .is_ok()
}

fn dump_nodes() -> Result<String, String> {
    let output = Command::new("pw-dump")
        .output()
        .map_err(|e| format!("pw-dump failed: {e}"))?;
    if !output.status.success() {
        return Err(format!("pw-dump exit status: {}", output.status));
    }
    String::from_utf8(output.stdout).map_err(|e| format!("pw-dump invalid UTF-8: {e}"))
}

fn contains_node(dump: &str, name: &str) -> bool {
    dump.contains(&format!("\"{name}\""))
}

fn doctor() -> Result<(), String> {
    for name in ["pw-loopback", "pw-play", "pw-dump"] {
        if !check_tool(name) {
            return Err(format!("{name} is missing (install pipewire tools)"));
        }
    }
    let dump = dump_nodes()?;
    println!("PipeWire responded. Found {} bytes of graph data.", dump.len());
    println!("PipeWire node.name identifiers (pass exact --mic and --monitor):");
    println!("  pw-dump | grep -E 'node.name|media.class'");
    println!("  wpctl status");
    println!("No configuration or audio-device defaults changed.");
    Ok(())
}

fn verify_files(config: &Config) -> Result<(), String> {
    let mut keys=std::collections::BTreeSet::new();
    for (id,path) in &config.cues {
        if !keys.insert(id) {
            return Err("duplicate cue".into());
        }
        let meta=fs::metadata(path)
            .map_err(|e|format!("cue {id}: {}: {e}",path.display()))?;
        if !meta.is_file() || meta.len()==0 {
            return Err(format!("cue {id} must be a readable nonempty regular file"));
        }
        fs::File::open(path).map_err(|e|format!("cue {id}: cannot open file: {e}"))?;
    }
    Ok(())
}

fn stop_child(child: &mut Child) {
    let _ = child.kill();
    let _ = child.wait();
}

// Gesture state belongs to this foreground engine only. No timer thread,
 // input device, persistent history, or delayed single-key action.
#[derive(Default)]
struct DoubleTap(Option<(u16,Instant)>);
impl DoubleTap {
    fn tap(&mut self,id:u16,now:Instant)->bool {
        if let Some((previous,first))=self.0 {
            if previous==id {
                let elapsed=now.saturating_duration_since(first);
                if elapsed<Duration::from_millis(40) {return false;}
                if elapsed<=Duration::from_millis(400) {
                    self.0=None;
                    return true;
                }
            }
        }
        self.0=Some((id,now));
        false
    }
}
#[cfg(test)]
mod gesture_tests {
    use super::*;
    #[test]
    fn double_tap_boundaries_and_reset(){
        let start=Instant::now();
        let mut t=DoubleTap::default();
        let at=|ms|start+Duration::from_millis(ms);
        assert!(!t.tap(4,at(0)));
        assert!(!t.tap(4,at(39)));
        assert!(t.tap(4,at(40)));
        assert!(!t.tap(4,at(100)));
        assert!(!t.tap(4,at(501)));
        assert!(t.tap(4,at(901)));
        assert!(!t.tap(4,at(1000)));
        assert!(!t.tap(3,at(1100)));
        assert!(!t.tap(4,at(1200)));
        assert!(t.tap(4,at(1300)));
        assert!(!t.tap(4,at(1400)));
        t.0=None;
        assert!(!t.tap(4,at(1500)));
    }
}
#[derive(Default)]
struct CaptureGate {
    active:bool,
    keys:std::collections::VecDeque<String>,
    overflow:bool,
}
impl CaptureGate {
    fn set(&mut self,active:bool){
        self.active=active;self.keys.clear();self.overflow=false;
    }
    fn route(&mut self,chord:String)->bool{
        if !self.active{return false;}
        if self.keys.len()<2 && !self.overflow {self.keys.push_back(chord);}
        else {self.keys.clear();self.overflow=true;}
        true
    }
    fn poll(&mut self)->String{
        if !self.active{return "ERROR capture inactive".into();}
        if self.overflow{
            self.overflow=false;
            return "OK capture overflow".into();
        }
        self.keys.pop_front().map_or_else(||"OK capture empty".into(),|k|format!("OK capture {k}"))
    }
}
#[cfg(test)]
mod capture_tests {
    use super::*;
    #[test]
    fn gate_is_bounded_and_never_replays_keys(){
        let mut g=CaptureGate::default();
        assert!(!g.route("KP_4".into()));
        g.set(true);
        assert!(g.route("KP_4".into()));
        assert!(g.route("KP_7".into()));
        assert_eq!(g.poll(),"OK capture KP_4");
        assert_eq!(g.poll(),"OK capture KP_7");
        assert_eq!(g.poll(),"OK capture empty");
        for _ in 0..10{assert!(g.route("KP_1".into()));}
        assert_eq!(g.poll(),"OK capture overflow");
        assert!(g.route("KP_2".into()));
        g.set(false);
        assert!(g.keys.is_empty());
        assert!(!g.route("KP_3".into()));
    }
}
type GroupMap=Vec<(Vec<String>,Vec<u16>)>;
#[derive(Default)]
struct GroupRouter {
    map:GroupMap,
    exclusive:bool,
    pending:Option<(String,Instant)>,
}
enum GroupRoute { Legacy, Unassigned, Wait, Play(Vec<u16>) }
impl GroupRouter {
    fn replace(&mut self,map:GroupMap){self.map=map;self.pending=None;self.exclusive=true;}
    fn expire(&mut self,now:Instant)->Option<Vec<u16>>{
        let (first,at)=self.pending.as_ref()?;
        if now.saturating_duration_since(*at)<=Duration::from_millis(400){return None;}
        let ids=self.map.iter().find(|(s,_)|s.len()==1 && s[0]==*first)
            .map(|(_,ids)|ids.clone());
        self.pending=None;
        ids
    }
    fn route(&mut self,chord:&str,now:Instant)->GroupRoute{
        if let Some((first,at))=self.pending.take(){
            let elapsed=now.saturating_duration_since(at);
            if elapsed<=Duration::from_millis(400){
                if first==chord && elapsed<Duration::from_millis(40){
                    self.pending=Some((first,at));
                    return GroupRoute::Wait;
                }
                if let Some((_,ids))=self.map.iter().find(|(s,_)|
                    s.len()==2 && s[0]==first && s[1]==chord){
                    return GroupRoute::Play(ids.clone());
                }
                // A nonmatching second key cancels this attempted sequence.
                return GroupRoute::Wait;
            }
        }
        // Only ambiguous singles wait. All other singles stay immediate.
        if self.map.iter().any(|(s,_)|s.len()==2 && s[0]==chord){
            self.pending=Some((chord.into(),now));
            return GroupRoute::Wait;
        }
        if let Some((_,ids))=self.map.iter().find(|(s,_)|s.len()==1 && s[0]==chord){
            return GroupRoute::Play(ids.clone());
        }
        if self.map.iter().any(|(s,_)|s.iter().any(|k|k==chord)){return GroupRoute::Wait;}
        if self.exclusive{GroupRoute::Unassigned}else{GroupRoute::Legacy}
    }
}
fn choose_slot(ids:&[u16])->Result<u16,String>{
    if ids.is_empty(){return Err("empty group".into());}
    if ids.len()==1{return Ok(ids[0]);}
    let mut random=fs::File::open("/dev/urandom").map_err(|e|e.to_string())?;
    let n=ids.len() as u32;
    let limit=65536-(65536%n);
    for _ in 0..32 {
        let mut byte=[0u8;2];random.read_exact(&mut byte).map_err(|e|e.to_string())?;
        let x=u32::from(u16::from_le_bytes(byte));
        if x<limit{return Ok(ids[(x%n) as usize]);}
    }
    Err("random group selection exhausted its bounded attempts".into())
}
#[cfg(test)]
mod group_tests {
    use super::*;
    #[test]
    fn shared_prefix_double_tap_timeout_and_cancel(){
        let now=Instant::now();
        let at=|ms|now+Duration::from_millis(ms);
        let mut r=GroupRouter::default();
        r.replace(cuewire::parse_group_map("KP_1=0|KP_1,KP_1=1|KP_1,KP_2=2|KP_3=3|KP_4,KP_5=4").unwrap());
        assert!(matches!(r.route("KP_3",at(0)),GroupRoute::Play(v) if v==vec![3]));
        assert!(matches!(r.route("KP_1",at(0)),GroupRoute::Wait));
        assert!(r.expire(at(400)).is_none());
        assert_eq!(r.expire(at(401)),Some(vec![0]));
        assert!(r.expire(at(402)).is_none());
        assert!(matches!(r.route("KP_1",at(500)),GroupRoute::Wait));
        assert!(matches!(r.route("KP_1",at(539)),GroupRoute::Wait));
        assert!(matches!(r.route("KP_1",at(540)),GroupRoute::Play(v) if v==vec![1]));
        assert!(r.expire(at(1000)).is_none());
        assert!(matches!(r.route("KP_1",at(1100)),GroupRoute::Wait));
        assert!(matches!(r.route("KP_2",at(1500)),GroupRoute::Play(v) if v==vec![2]));
        assert!(matches!(r.route("KP_1",at(1600)),GroupRoute::Wait));
        assert!(matches!(r.route("KP_9",at(1700)),GroupRoute::Wait));
        assert!(r.expire(at(2200)).is_none());
        assert!(matches!(r.route("KP_4",at(2300)),GroupRoute::Wait));
        assert!(r.expire(at(2701)).is_none());
        assert!(r.pending.is_none());
        assert!(matches!(r.route("KP_1",at(2800)),GroupRoute::Wait));
        r.replace(vec![]);
        assert!(r.expire(at(3300)).is_none());
    }
    #[test]
    fn routes_single_pair_and_cancelled_prefix(){
        let now=Instant::now();
        let mut r=GroupRouter::default();
        assert!(matches!(r.route("KP_2",now),GroupRoute::Legacy));
        let mut empty=GroupRouter{exclusive:true,..GroupRouter::default()};
        assert!(matches!(empty.route("KP_2",now),GroupRoute::Unassigned));
        r.replace(cuewire::parse_group_map("KP_1=0,1|KP_4,KP_7=2").unwrap());
        assert!(matches!(r.route("KP_1",now),GroupRoute::Play(v) if v==vec![0,1]));
        assert!(matches!(r.route("KP_4",now),GroupRoute::Wait));
        assert!(matches!(r.route("KP_7",now),GroupRoute::Play(v) if v==vec![2]));
        assert!(matches!(r.route("KP_4",now),GroupRoute::Wait));
        assert!(matches!(r.route("KP_2",now),GroupRoute::Wait));
        assert!(matches!(r.route("KP_2",now),GroupRoute::Unassigned));
        assert!(matches!(r.route("KP_4",now),GroupRoute::Wait));
        assert!(matches!(r.route("KP_7",now+Duration::from_millis(401)),GroupRoute::Wait));
        assert!(cuewire::parse_group_map("KP_4=1|KP_4,KP_7=2").is_ok());
        assert!(cuewire::parse_group_map("KP_4,KP_7=1|KP_4,KP_7=2").is_err());
        assert!(cuewire::parse_group_map("KP_4=1|KP_7=1").is_err());
        for _ in 0..32{assert!([0,1].contains(&choose_slot(&[0,1]).unwrap()));}
        r.replace(vec![]);
        assert!(matches!(r.route("KP_1",now),GroupRoute::Unassigned));
    }
}
struct PrepareJob {
    id:u16,
    path:PathBuf,
    worker:thread::JoinHandle<Result<loudness_live::Track,String>>,
}
struct Supervisor {
    config: Config,
    pid: u32,
    bridge: Child,
    voice: Option<Child>,
    cue_players: Vec<Child>,
    cue_active: Option<u16>,
    double_tap:DoubleTap,
    capture:CaptureGate,
    groups:GroupRouter,
    preparing:Option<PrepareJob>,
    prepare_result:Option<(u16,Result<(),String>)>,
    pcm: Option<pcm_live::Pcm>,
}

impl Drop for Supervisor {
    fn drop(&mut self) {
        self.stop_cue();
        self.pcm=None;
        if let Some(child)=self.voice.as_mut() {
            stop_child(child);
        }
        stop_child(&mut self.bridge);
        eprintln!("[cuewire] owned PipeWire processes closed");
    }
}

impl Supervisor {
    fn new(config: Config, pcm:bool, library:Option<loudness_live::Library>) -> Result<Self, String> {
        // Normalized tracks were checked on the actual open descriptor. A
        // directory change between analysis and startup is handled at play.
        if library.is_none(){verify_files(&config)?;}
        for cmd in ["pw-loopback", "pw-play", "pw-dump"] {
            if !check_tool(cmd) {
                return Err(format!("missing required PipeWire tool: {cmd}"));
            }
        }
        let graph=dump_nodes()?;
        if !contains_node(&graph,&config.mic) {
            return Err(format!("physical microphone not found: {}",config.mic));
        }
        if !contains_node(&graph,&config.monitor) {
            return Err(format!("monitor output not found: {}",config.monitor));
        }
        if config.mic==config.monitor {
            return Err("microphone and monitor cannot be same node".into());
        }
        let pid=process::id();
        if contains_node(&graph,&mix_name(pid)) || contains_node(&graph,&source_name(pid)) {
            return Err("CueWire graph node names already exist".into());
        }
        let bridge=spawn(&bridge_command(pid,config.latency_ms))
            .map_err(|e|format!("cannot launch pw-loopback bridge: {e}"))?;
        let mut owner=Self{
            config,pid,bridge,voice:None,cue_players:Vec::new(),cue_active:None,double_tap:DoubleTap::default(),capture:CaptureGate::default(),groups:GroupRouter{exclusive:pcm,..GroupRouter::default()},preparing:None,prepare_result:None,pcm:None
        };
        owner.wait_for_graph(Duration::from_secs(4))?;
        if pcm {
            owner.pcm=Some(pcm_live::Pcm::new(&owner.config,pid,library)?);
        } else {
            let voice=spawn(&voice_command(&owner.config,pid))
                .map_err(|e|format!("cannot launch physical microphone route: {e}"))?;
            owner.voice=Some(voice);
        }
        // Bridge and voice are owned; they cannot outlive this foreground process.
        Ok(owner)
    }

    fn wait_for_graph(&mut self, timeout:Duration)->Result<(), String>{
        let start=Instant::now();
        while start.elapsed()<timeout {
            if INTERRUPTED.load(Ordering::SeqCst) {return Err("interrupted while starting".into());}
            if let Some(status)=self.bridge.try_wait().map_err(|e|e.to_string())? {
                return Err(format!("virtual microphone bridge exited unexpectedly: {status}"));
            }
            if let Ok(graph)=dump_nodes(){
                if contains_node(&graph,&mix_name(self.pid)) &&
                   contains_node(&graph,&source_name(self.pid)) {
                    return Ok(());
                }
            }
            thread::sleep(Duration::from_millis(if start.elapsed()<Duration::from_millis(300){20}else{60}));
        }
        Err("virtual source/sink not visible in pw-dump within 4s".into())
    }

    fn stop_cue(&mut self){
        if let Some(p)=self.pcm.as_mut(){p.stop();}
        for player in &mut self.cue_players {
            stop_child(player);
        }
        self.cue_players.clear();
        self.cue_active=None;
    }

    fn play(&mut self,id:u16)->Result<String,String>{
        let file=self.config.cues.get(&id)
            .ok_or_else(||format!("cue {id} is not configured"))?
            .clone();
        if !file.exists(){return Err(format!("cue {id}: source file disappeared"));}
        if let Some(p)=self.pcm.as_mut(){
            p.play(id,&file)?;
            return Ok(format!("playing cue {id} through single PCM stream"));
        }
        self.stop_cue();
        // Exactly targeted PipeWire routes: one copy into the virtual mic
        // mix input, another copy into the user's explicit monitor sink.
        let mic=spawn(&cue_command(&mix_name(self.pid),&file))
            .map_err(|e|format!("cue into virtual mic failed: {e}"))?;
        self.cue_players.push(mic);
        let monitor=spawn(&cue_command(&self.config.monitor,&file))
            .map_err(|e|{
                self.stop_cue();
                format!("cue into monitor failed: {e}")
            })?;
        self.cue_players.push(monitor);
        self.cue_active=Some(id);
        Ok(format!("playing cue {id} into virtual mic and monitor"))
    }

    fn active_cue(&self)->Option<u16>{
        match self.pcm.as_ref(){Some(p)=>p.active(),None=>self.cue_active}
    }
    fn begin_prepare(&mut self,id:u16,path:PathBuf)->Result<String,String>{
        if !self.pcm.as_ref().is_some_and(|p|p.can_prepare()){
            return Err("live import requires normalized PCM".into());
        }
        if self.preparing.is_some(){return Err("another track is being prepared".into());}
        // A replacement may refresh the same path in its original slot only.
        if usize::from(id)>=cuewire::MAX_TRACKS ||
            self.config.cues.get(&id).is_some_and(|p|p!=&path) ||
            self.config.cues.iter().any(|(i,p)|*i!=id && p==&path){
            return Err("prepared track ID or path already used, or capacity exceeded".into());
        }
        let source=path.clone();
        // Only this explicitly requested task is concurrent; the audio
        // thread never runs FFmpeg or joins a running analysis.
        let worker=thread::Builder::new().name("cuewire-track-prepare".into())
            .spawn(move||loudness_live::analyze_live(&source)).map_err(|e|e.to_string())?;
        self.preparing=Some(PrepareJob{id,path,worker});
        self.prepare_result=None;
        Ok(format!("OK preparing {id}"))
    }

    fn finish_prepare(&mut self){
        if !self.preparing.as_ref().is_some_and(|j|j.worker.is_finished()){return;}
        let PrepareJob{id,path,worker}=self.preparing.take().unwrap();
        let result=worker.join().map_err(|_|"track analysis panicked".to_string())
            .and_then(|r|r).and_then(|track|{
                if self.config.cues.get(&id).is_some_and(|old|old!=&path){
                    return Err("track ID became occupied".into());
                }
                let current=cuewire::mixer::wav_stream::open_regular(&path)
                    .map_err(|_|"track disappeared during import")?;
                if cuewire::mixer::wav_stream::FileStamp::of(&current).map_err(|_|"stat failed")?!=track.stamp{
                    return Err("track replaced during import".into());
                }
                self.pcm.as_mut().ok_or("PCM stopped")?.insert_prepared(id,track)?;
                self.config.cues.insert(id,path);Ok(())
            });
        self.prepare_result=Some((id,result));
    }

    fn prepare_status(&self)->String{
        if let Some(j)=self.preparing.as_ref(){return format!("OK preparing {}",j.id);}
        match self.prepare_result.as_ref(){
            None=>"OK prepare idle".into(),
            Some((id,Ok(())))=>format!("OK prepared {id}"),
            Some((id,Err(e)))=>format!("ERROR prepare {id}: {}",e.chars()
                .map(|c|if c.is_ascii_graphic() || c==' '{c}else{' '}).take(180).collect::<String>())
        }
    }

    fn poll(&mut self)->Result<(), String>{
        self.finish_prepare();
        if let Some(status)=self.bridge.try_wait().map_err(|e|e.to_string())? {
            return Err(format!("virtual microphone node exited: {status}"));
        }
        if let Some(p)=self.pcm.as_mut(){return p.poll();}
        if let Some(voice)=self.voice.as_mut() {
            if let Some(status)=voice.try_wait().map_err(|e|e.to_string())? {
                return Err(format!("physical microphone stream exited: {status}"));
            }
        }
        if !self.cue_players.is_empty() {
            let mut finished=false;
            for p in &mut self.cue_players{
                if p.try_wait().map_err(|e|e.to_string())?.is_some(){finished=true;}
            }
            if finished{self.stop_cue();}
        }
        Ok(())
    }

    fn play_group(&mut self,ids:Vec<u16>)->String{
        self.double_tap.0=None;
        if ids.len()==1 && self.active_cue().is_some_and(|id|ids.contains(&id)){
            self.stop_cue();
            "OK group stopped".into()
        }else{
            match choose_slot(&ids).and_then(|id|self.play(id)){
                Ok(s)=>format!("OK {s}"),
                Err(e)=>format!("ERROR {e}"),
            }
        }
    }

    fn flush_group_timeout(&mut self,now:Instant){
        if let Some(ids)=self.groups.expire(now){
            let result=self.play_group(ids);
            if result.starts_with("ERROR "){eprintln!("[cuewire] {result}");}
        }
    }

    fn apply(&mut self,ctl:Control)->(String,bool){
        if matches!(&ctl,Control::Play(_)|Control::Toggle(_)|Control::Stop|Control::Quit){
            self.double_tap.0=None;
            self.groups.pending=None;
        }
        match ctl{
            Control::PrepareTrack(id,path)=>(self.begin_prepare(id,path).unwrap_or_else(|e|format!("ERROR {e}")),false),
            Control::PreparePoll=>(self.prepare_status(),false),
            Control::PreparedIds=>{
                let ids=self.config.cues.keys().map(|n|n.to_string()).collect::<Vec<_>>().join(",");
                (format!("OK prepared-ids {}",if ids.is_empty(){"-"}else{&ids}),false)
            },
            Control::GroupMap(map)=>{
                if self.pcm.is_none() || map.iter().flat_map(|(_,ids)|ids).any(|id|!self.config.cues.contains_key(id)){
                    return ("ERROR groups require prepared PCM slots".into(),false);
                }
                self.groups.replace(map);self.double_tap.0=None;
                ("OK groups applied".into(),false)
            },
            Control::Capture(active)=>{
                self.groups.pending=None;
                self.double_tap.0=None;
                self.capture.set(active);
                (format!("OK capture {}",if active{"on"}else{"off"}),false)
            },
            Control::CapturePoll=>(self.capture.poll(),false),
            Control::Hotkey(n,double,chord)=>{
                if self.capture.route(chord.clone()){return ("OK captured".into(),false);}
                let now=Instant::now();
                self.flush_group_timeout(now);
                match self.groups.route(&chord,now){
                    GroupRoute::Wait=>{self.double_tap.0=None;("OK awaiting group sequence".into(),false)},
                    GroupRoute::Play(ids)=>(self.play_group(ids),false),
                    GroupRoute::Unassigned=>{self.double_tap.0=None;("OK unassigned".into(),false)},
                    GroupRoute::Legacy=>if double{self.apply(Control::Tap(n))}else{self.apply(Control::Toggle(n))}
                }
            },
            Control::Tap(_) | Control::Toggle(_) | Control::Play(_) if self.capture.active=>
                ("ERROR playback blocked during binding capture".into(),false),
            Control::Tap(n)=>{
                if !self.config.cues.contains_key(&n){
                    return (format!("ERROR cue {n} is not configured"),false);
                }
                if self.double_tap.tap(n,Instant::now()){
                    self.apply(Control::Toggle(n))
                }else{("OK awaiting double tap".into(),false)}
            },
            Control::Play(n)=>match self.play(n){
                Ok(x)=>(format!("OK {x}"),false),
                Err(e)=>(format!("ERROR {e}"),false)
            },
            Control::Toggle(n)=>{
                if self.active_cue()==Some(n){
                    self.stop_cue();
                    (format!("OK cue {n} stopped by toggle"),false)
                }else{
                    match self.play(n){
                        Ok(x)=>(format!("OK {x}"),false),
                        Err(e)=>(format!("ERROR {e}"),false)
                    }
                }
            },
            Control::Stop=>{
                self.stop_cue();
                ("OK cue stopped".into(),false)
            },
            Control::Status=>(
                format!(
                    "OK mic={} input={} virtual_source={} monitor={} active_cue={:?}",
                    self.config.mic,mix_name(self.pid),
                    source_name(self.pid),self.config.monitor,self.active_cue()
                ),false
            ),
            Control::Normalization(slot)=>(self.pcm.as_ref().map_or_else(||"OK normalization=off mode=raw".into(),|p|p.normalization(slot)),false),
            Control::Scope=>(self.pcm.as_ref().map_or_else(||"ERROR scope unavailable in RAW".into(),|p|p.scope()),false),
            Control::Gains=>(self.pcm.as_ref().map_or_else(||"ERROR PCM gains unavailable in RAW".into(),|p|p.gains()),false),
            Control::Gain(name,value)=>{
                let result=match self.pcm.as_mut(){Some(p)=>p.gain(&name,value),None=>Err("PCM gains unavailable in RAW".into())};
                (match result{Ok(())=>format!("OK gain {name} target={value}"),Err(e)=>format!("ERROR {e}")},false)
            },
            Control::Quit=>("OK shutting down".into(),true),
            Control::Help=>(
                "OK commands: play 0..9 | toggle 0..9 | stop | status | quit".into(),false
            ),
        }
    }
}

struct SocketGuard(PathBuf);
impl Drop for SocketGuard {
    fn drop(&mut self) {
        let _=fs::remove_file(&self.0);
    }
}

struct Event {
    command:Control,
    answer:Option<mpsc::Sender<String>>
}

// Linux poll(2). Wake immediately on the next control connection, retaining
// the 20 ms upper bound for observing shutdown while idle.
fn wait_control(listener:&UnixListener)->io::Result<()> {
    use std::os::fd::AsRawFd;
    #[repr(C)]
    struct PollFd { fd:i32, events:i16, revents:i16 }
    unsafe extern "C" { fn poll(fds:*mut PollFd,nfds:std::ffi::c_ulong,timeout:i32)->i32; }
    let mut fd=PollFd{fd:listener.as_raw_fd(),events:1,revents:0}; // POLLIN
    // SAFETY: fd is one initialized writable pollfd for the live borrowed listener.
    let count=unsafe{poll(&mut fd,1,20)};
    if count<0{return Err(io::Error::last_os_error());}
    Ok(())
}

fn serve_socket(listener:UnixListener,tx:mpsc::Sender<Event>,running:Arc<AtomicBool>){
    while running.load(Ordering::SeqCst) && !INTERRUPTED.load(Ordering::SeqCst) {
        match listener.accept(){
            Ok((mut stream,_))=>{
                let _=stream.set_read_timeout(Some(Duration::from_millis(500)));
                let _=stream.set_write_timeout(Some(Duration::from_millis(500)));
                let mut line=String::new();
                let read=BufReader::new((&mut stream).take((cuewire::MAX_GROUP_MAP+12) as u64)).read_line(&mut line);
                if read.is_ok() && line.len()<=cuewire::MAX_GROUP_MAP+11 && line.ends_with('\n') && (line.len()<128 || line.starts_with("group-map ") || line.starts_with("prepare-track ")) {
                    let words:Vec<String>=line.split_whitespace().map(str::to_string).collect();
                    match parse_control(&words){
                        Ok(command)=>{
                            let (sx,rx)=mpsc::channel();
                            if tx.send(Event{command,answer:Some(sx)}).is_ok(){
                                let answer=rx.recv_timeout(Duration::from_secs(2))
                                    .unwrap_or_else(|_|"ERROR request timed out".into());
                                let _=writeln!(stream,"{answer}");
                            }
                        }
                        Err(e)=>{let _=writeln!(stream,"ERROR {e}");}
                    }
                }else{
                    let _=writeln!(stream,"ERROR invalid or empty control message");
                }
            },
            Err(e) if e.kind()==io::ErrorKind::WouldBlock=>{
                if let Err(e)=wait_control(&listener){
                    if e.kind()!=io::ErrorKind::Interrupted{break;}
                }
            }
            Err(e) if e.kind()==io::ErrorKind::Interrupted=>continue,
            Err(_)=>break
        }
    }
}

fn start_terminal(tx:mpsc::Sender<Event>){
    thread::spawn(move||{
        let stdin=io::stdin();
        for line in stdin.lock().lines(){
            let Ok(line)=line else {break;};
            let words:Vec<String>=line.split_whitespace().map(str::to_string).collect();
            match parse_control(&words) {
                Ok(command)=>{if tx.send(Event{command,answer:None}).is_err(){break;}},
                Err(e)=>eprintln!("[cuewire] {e}")
            }
        }
    });
}

fn run(mut config:Config,pcm:bool,normalize:bool)->Result<(),String>{
    if pcm && !fs::read_to_string("/proc/self/cgroup").map_err(|e|e.to_string())?.lines().any(|l|l.ends_with("/cuewire-hotkeys.scope")) {
        return Err("experimental PCM requires managed CueWire scope".into());
    }
    register_signals();
    let path=socket_path()?;
    if path.exists() {
        return Err(format!("socket {} already exists; a CueWire instance or stale socket may be present. Never delete an active socket automatically.",path.display()));
    }
    let library=if normalize {
        let tracks=loudness_live::prepare(&config)?;
        config.cues.retain(|id,_|tracks.contains_key(id));
        Some(tracks)
    } else {None};
    if INTERRUPTED.load(Ordering::SeqCst){return Err("interrupted before audio startup".into());}
    let listener=UnixListener::bind(&path).map_err(|e|format!("control socket bind failed: {e}"))?;
    let _socket=SocketGuard(path.clone());
    fs::set_permissions(&path,fs::Permissions::from_mode(0o600))
        .map_err(|e|format!("cannot secure control socket: {e}"))?;
    listener.set_nonblocking(true).map_err(|e|e.to_string())?;
    let mut manager=Supervisor::new(config,pcm,library)?;
    let (tx,rx)=mpsc::channel::<Event>();
    let alive=Arc::new(AtomicBool::new(true));
    let worker_alive=Arc::clone(&alive);
    let server=thread::spawn(move||serve_socket(listener,tx.clone(),worker_alive));
    // Separate sender: the interactive stdin thread may remain blocked until exit,
    // but cannot keep the foreground process alive or leak an external daemon.
    let (in_tx,in_rx)=mpsc::channel::<Event>();
    start_terminal(in_tx);
    println!("[cuewire] ready: {}",source_name(manager.pid));
    println!("[cuewire] socket: {}",path.display());
    println!("[cuewire] enter play N / stop / status / quit; Ctrl+C cleans up");
    println!("[cuewire] select the named CueWire Microphone in Steam/game settings");
    let mut ended=false;
    let mut runtime_error=None;
    let runtime_started=Instant::now();
    let mut reported_cue=manager.active_cue();
    while !ended && !INTERRUPTED.load(Ordering::SeqCst){
        if let Err(e)=manager.poll(){runtime_error=Some(e);break;}
        if manager.active_cue()!=reported_cue{
            eprintln!("[cuewire/event] elapsed_ms={} cue-transition {:?} -> {:?}",runtime_started.elapsed().as_millis(),reported_cue,manager.active_cue());
            reported_cue=manager.active_cue();
        }
        for message in [rx.try_recv().ok(),in_rx.try_recv().ok()].into_iter().flatten(){
            let quiet=matches!(message.command,Control::Status|Control::Gains|Control::Scope|Control::Normalization(_)|Control::Capture(_)|Control::CapturePoll|Control::PreparePoll|Control::PreparedIds|Control::PrepareTrack(..)|Control::Hotkey(..));
            // Semantic control only: never record raw keys or chord strings.
            match &message.command {
                Control::Play(n)|Control::Toggle(n)|Control::Tap(n)|Control::Hotkey(n,..)=>
                    eprintln!("[cuewire/event] elapsed_ms={} cue-request id={n}",runtime_started.elapsed().as_millis()),
                Control::Stop=>eprintln!("[cuewire/event] elapsed_ms={} cue-stop",runtime_started.elapsed().as_millis()),
                Control::Quit=>eprintln!("[cuewire/event] elapsed_ms={} engine-quit-request",runtime_started.elapsed().as_millis()),
                _=>{}
            }
            let (response,quit)=manager.apply(message.command);
            if let Some(answer)=message.answer {let _=answer.send(response.clone());}
            if !quiet {println!("[cuewire] {response}");}
            if quit {ended=true;}
        }
        if !ended && !INTERRUPTED.load(Ordering::SeqCst){
            manager.flush_group_timeout(Instant::now());
        }
        if manager.active_cue()!=reported_cue{
            eprintln!("[cuewire/event] elapsed_ms={} cue-transition {:?} -> {:?}",runtime_started.elapsed().as_millis(),reported_cue,manager.active_cue());
            reported_cue=manager.active_cue();
        }
        thread::sleep(Duration::from_millis(if pcm {1} else {25}));
    }
    alive.store(false,Ordering::SeqCst);
    let _=server.join();
    drop(manager);
    if let Some(e)=runtime_error{Err(e)}else{Ok(())}
}

fn ctl(action:Control)->Result<(),String>{
    let path=socket_path()?;
    let mut s=UnixStream::connect(&path).map_err(|e|format!("no running CueWire instance: {e}"))?;
    s.set_read_timeout(Some(Duration::from_secs(3))).map_err(|e|e.to_string())?;
    let cmd=match action{
        Control::Play(id)=>format!("play {id}"),
        Control::Toggle(id)=>format!("toggle {id}"),
        Control::Tap(id)=>format!("tap {id}"),
        Control::Hotkey(id,double,chord)=>format!("hotkey {id} {} {chord}",if double{"double"}else{"single"}),
        Control::Capture(active)=>format!("capture {}",if active{"on"}else{"off"}),
        Control::CapturePoll=>"capture-poll".into(),
        Control::PreparePoll=>"prepare-poll".into(),
        Control::PreparedIds=>"prepared-ids".into(),
        Control::PrepareTrack(id,path)=>format!("prepare-track {id} {}",path.to_str().ok_or("path must be UTF-8")?.as_bytes().iter().map(|b|format!("{b:02x}")).collect::<String>()),
        Control::GroupMap(map)=>format!("group-map {}",if map.is_empty(){"-".into()}else{map.iter().map(|(s,ids)|format!("{}={}",s.join(","),ids.iter().map(|id|id.to_string()).collect::<Vec<_>>().join(","))).collect::<Vec<_>>().join("|")}),
        Control::Stop=>"stop".into(),
        Control::Status=>"status".into(),
        Control::Quit=>"quit".into(),
        Control::Help=>"help".into(),
        Control::Gains=>"gains".into(),
        Control::Scope=>"scope".into(),
        Control::Gain(name,value)=>format!("gain {name} {value}"),
        Control::Normalization(slot)=>slot.map_or_else(||"normalization".into(),|n|format!("normalization {n}"))
    };
    writeln!(s,"{cmd}").map_err(|e|e.to_string())?;
    let mut answer=String::new();
    BufReader::new(&mut s).read_line(&mut answer).map_err(|e|e.to_string())?;
    if !answer.starts_with("OK "){return Err(answer.trim().to_string());}
    println!("{}",answer.trim());
    Ok(())
}

fn run_e(args:&[String])->Result<(),String>{
    // Replace this process, do not introduce a second supervisor.
    // Python argparse owns the remaining mode-specific arguments.
    if args.len()<2 || args[0]!="--python" {
        return Err("run-e requires --python ABSOLUTE_PATH first; then --mic NODE --bridge PATH".into());
    }
    let python=PathBuf::from(&args[1]);
    if !python.is_absolute() || !python.is_file(){
        return Err("--python must name an existing absolute executable path".into());
    }
    let script=PathBuf::from("tools/voice_m91_terminal.py");
    if !script.is_file(){
        return Err("run-e must be launched from the CueWire repository root".into());
    }
    let error=Command::new(python).arg(script).args(&args[2..]).exec();
    Err(format!("cannot exec E supervisor: {error}"))
}

fn main(){
    let args:Vec<String>=env::args().skip(1).collect();
    if args.first().map(String::as_str)==Some("run-e"){
        if let Err(e)=run_e(&args[1..]){
            eprintln!("cuewire: {e}");
            process::exit(2);
        }
        return;
    }
    let result=match parse(&args){
        Ok(Action::Help)=>{print!("{HELP}");Ok(())},
        Ok(Action::Doctor)=>doctor(),
        Ok(Action::Run(config))=>run(config,false,false),
        Ok(Action::RunPcm(config))=>run(config,true,false),
        Ok(Action::RunPcmNormalized(config))=>run(config,true,true),
        Ok(Action::Control(action))=>ctl(action),
        Err(e)=>Err(e)
    };
    if let Err(e)=result{
        eprintln!("cuewire: {e}");
        process::exit(2);
    }
}
