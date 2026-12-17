//! M8.3a experimental pipe transport. One capture clock, two bounded
//! output pipes, no raw microphone loopback and no independent cue players.
//! Not a native real-time PipeWire callback; fail closed on stalled I/O.
use crate::loudness_live;
use cuewire::{Config,mix_name,mixer::{
    engine::{Gain,Gains,Output,TrackGain},stream::Stream,
    wav_stream::{WavDecoder,Pump},
}};
use std::{io::{self,Read,Write},os::fd::AsRawFd,
    process::{Child,ChildStdin,ChildStdout,Command,Stdio},
    time::{Duration,Instant}};

const GRAPH:&str=include_str!("pcm_graph.py");
const FRAMES:usize=240;
// M8.3b: enough bounded transport headroom for bursty pw-cat I/O.
const PIPE_BYTES:i32=16_384;
const MIN_PIPE_BYTES:i32=8_192;
const STALL:Duration=Duration::from_millis(750);
const GRAPH_PERIOD:Duration=Duration::from_secs(2);
unsafe extern "C" {fn fcntl(fd:i32,cmd:i32,...)->i32;}

fn pipe_setup(fd:i32)->io::Result<()> {
    // Linux x86_64 F_SETPIPE_SZ/F_GETPIPE_SZ, F_GETFL/F_SETFL.
    // Prefer 16 KiB, permit a smaller existing capacity only within
    // the explicit experimental range. Never modify system settings.
    let _=unsafe{fcntl(fd,1031,PIPE_BYTES)};
    let capacity=unsafe{fcntl(fd,1032)};
    if !(MIN_PIPE_BYTES..=PIPE_BYTES).contains(&capacity) {
        return Err(io::Error::other(format!(
            "PCM pipe capacity {capacity} outside {MIN_PIPE_BYTES}..{PIPE_BYTES} bytes")));
    }
    let flags=unsafe{fcntl(fd,3)};
    if flags<0 || unsafe{fcntl(fd,4,flags|0o4000)}<0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}
fn err(e:impl std::fmt::Debug)->String {format!("{e:?}")}

struct Owned(Child);
impl Drop for Owned {
    fn drop(&mut self){
        if !matches!(self.0.try_wait(),Ok(Some(_))) {
            let _=self.0.kill();let _=self.0.wait();
        }
    }
}
impl Owned {
    fn running(&mut self,role:&str)->Result<(),String>{
        let pid=self.0.id();
        match self.0.try_wait().map_err(|e|format!("PCM {role} pid={pid} wait: {e}"))? {
            None=>Ok(()),Some(s)=>Err(format!("PCM transport exited: role={role} pid={pid} status={s}"))
        }
    }
}
fn command(record:bool,target:&str,name:&str,latency:u32,channels:u8)->Command {
    // pw-cat raw capture uses fwrite and playback uses fread. Avoid
    // additional libc stdio batching on the live PCM endpoints.
    // stdbuf execs the actual tool; there is no resident wrapper.
    let mut cmd=Command::new("stdbuf");
    cmd.args(["-i0","-o0",if record{"pw-record"}else{"pw-play"}]);
    let props=format!(r#"{{"node.name":"{name}","node.dont-fallback":true,"node.dont-reconnect":true,"node.dont-move":true,"state.restore-props":false}}"#);
    cmd.args(["--raw","--format=f32","--rate=48000","--volume=1","--quality=10"])
       .arg(format!("--channels={channels}"))
       .arg(if channels==1{"--channel-map=mono"}else{"--channel-map=stereo"})
       .arg(format!("--latency={latency}ms")).arg(format!("--target={target}"))
       .arg(format!("--properties={props}")).arg("-")
       .stderr(Stdio::inherit());
    cmd
}
fn capture(target:&str,name:&str,latency:u32)->Result<(Owned,ChildStdout),String>{
    let mut child=Owned(command(true,target,name,latency,1)
        .stdin(Stdio::null()).stdout(Stdio::piped()).spawn().map_err(err)?);
    let pipe=child.0.stdout.take().ok_or("missing capture pipe")?;
    pipe_setup(pipe.as_raw_fd()).map_err(err)?;
    Ok((child,pipe))
}
fn playback(target:&str,name:&str,latency:u32,channels:u8)->Result<(Owned,ChildStdin),String>{
    let mut child=Owned(command(false,target,name,latency,channels)
        .stdin(Stdio::piped()).stdout(Stdio::null()).spawn().map_err(err)?);
    let pipe=child.0.stdin.take().ok_or("missing playback pipe")?;
    pipe_setup(pipe.as_raw_fd()).map_err(err)?;
    Ok((child,pipe))
}
fn graph_command(mode:&str,args:&[String])->Command {
    let mut cmd=Command::new("python3");
    cmd.args(["-c",GRAPH,mode]).args(args).stdin(Stdio::null());
    cmd
}
fn transient(e:&io::Error)->bool{
    matches!(e.kind(),io::ErrorKind::WouldBlock|io::ErrorKind::Interrupted)
}
fn flush(pipe:&mut impl Write,bytes:&[u8],offset:&mut usize)->io::Result<bool>{
    if *offset==bytes.len(){return Ok(false);}
    match pipe.write(&bytes[*offset..]){
        Ok(0)=>Err(io::Error::new(io::ErrorKind::WriteZero,"PCM write zero")),
        Ok(n)=>{*offset+=n;Ok(true)},
        Err(e) if transient(&e)=>Ok(false),
        Err(e)=>Err(e),
    }
}

// Only the latest 12 ms of actual mixer contributions, in RAM.
// Snapshot queries do not advance the mixer or retain a history.
const SCOPE_FRAMES:usize=576;
#[derive(Default)]
struct Scope {
    frames:std::collections::VecDeque<[f64;2]>,
    cursor:u64,
}
impl Scope {
    fn push(&mut self,o:&[Output]){
        for x in o {
            if self.frames.len()==SCOPE_FRAMES {self.frames.pop_front();}
            self.frames.push_back([x.voice_send_pre*x.send_attenuation,
                                   x.music_send_pre*x.send_attenuation]);
            self.cursor=self.cursor.saturating_add(1);
        }
    }
    fn reply(&self)->String{
        use std::fmt::Write as _;
        if self.frames.len()!=SCOPE_FRAMES{return "ERROR scope warming".into();}
        let mut reply=format!("OK scope-v1 {} ",self.cursor);
        for channel in 0..2 {
            if channel!=0 {reply.push(' ');}
            // Signed max-magnitude pool of three actual even-projected
            // samples per bin; 96 values per branch, outer edge to center.
            for i in 0..96{
                let mut chosen=0.0f64;
                for j in i*3..i*3+3{
                    let x=(self.frames[j][channel]+self.frames[SCOPE_FRAMES-1-j][channel])*0.5;
                    if x.abs()>chosen.abs(){chosen=x;}
                }
                let bits=(chosen.clamp(-1.,1.) as f32).to_bits();
                let _=write!(reply,"{bits:08x}");
            }
        }
        reply
    }
}

struct Block {
    capture:[u8;FRAMES*4],
    used:usize,
    send:[u8;FRAMES*4],
    local:[u8;FRAMES*8],
    send_offset:usize,
    local_offset:usize,
    frames:usize,
}
impl Block {
    fn new()->Self{Self{capture:[0;FRAMES*4],used:0,send:[0;FRAMES*4],
        local:[0;FRAMES*8],send_offset:0,local_offset:0,frames:0}}
    fn pending(&self)->bool {
        self.send_offset<self.frames*4 || self.local_offset<self.frames*8
    }
    fn encode_with_scope(&mut self,stream:&mut Stream,scope:&mut Scope)->Result<(),String>{
        if self.pending(){return Err("pending PCM block".into());}
        let n=self.used/4;
        if n==0{return Ok(());}
        let mut voice=[0.;FRAMES];
        let mut out=[Output::default();FRAMES];
        for (i,x) in voice[..n].iter_mut().enumerate(){
            *x=f32::from_le_bytes(self.capture[i*4..i*4+4].try_into().unwrap());
        }
        stream.render(&voice[..n],&mut out[..n]).map_err(err)?;
        scope.push(&out[..n]);
        for (i,x) in out[..n].iter().enumerate(){
            self.send[i*4..i*4+4].copy_from_slice(&x.virtual_mic.to_le_bytes());
            self.local[i*8..i*8+4].copy_from_slice(&x.local_left.to_le_bytes());
            self.local[i*8+4..i*8+8].copy_from_slice(&x.local_right.to_le_bytes());
        }
        self.capture.copy_within(n*4..self.used,0);
        self.used-=n*4;
        self.frames=n;self.send_offset=0;self.local_offset=0;
        Ok(())
    }
}

pub struct Pcm {
    capture_child:Owned,
    send_child:Owned,
    local_child:Owned,
    input:ChildStdout,
    send:ChildStdin,
    local:ChildStdin,
    stream:Stream,
    decoder:Option<WavDecoder>,
    normalization:Option<loudness_live::Library>,
    block:Block,
    scope:Scope,
    graph_args:Vec<String>,
    check:Option<Owned>,
    check_started:Instant,
    last_check:Instant,
    last_input:Instant,
    last_send:Instant,
    last_local:Instant,
}

impl Pcm {
    pub fn new(config:&Config,pid:u32,normalization:Option<loudness_live::Library>)->Result<Self,String>{
        if cfg!(not(target_endian="little")) || !cfg!(target_os="linux"){
            return Err("M8 transport requires little-endian Linux".into());
        }
        let mut names=vec![config.mic.clone(),mix_name(pid),config.monitor.clone(),
            format!("cuewire.pcm.capture.{pid}"),format!("cuewire.pcm.send.{pid}"),
            format!("cuewire.pcm.local.{pid}")];
        let result=graph_command("resolve",&names[..3]).output().map_err(err)?;
        if !result.status.success(){return Err(format!("PCM target resolve: {}",String::from_utf8_lossy(&result.stderr)));}
        let raw=String::from_utf8(result.stdout).map_err(err)?;
        let serials:Vec<_>=raw.split_whitespace().map(str::to_string).collect();
        if serials.len()!=3 || serials.iter().any(|s|s.is_empty()||!s.bytes().all(|b|b.is_ascii_digit())){
            return Err("invalid PCM target serials".into());
        }
        let (capture_child,input)=capture(&serials[0],&names[3],config.latency_ms)?;
        let (send_child,send)=playback(&serials[1],&names[4],config.latency_ms,1)?;
        let (local_child,local)=playback(&serials[2],&names[5],config.latency_ms,2)?;
        names.extend(serials);
        let result=graph_command("startup",&names).output().map_err(err)?;
        if !result.status.success(){return Err(format!("PCM graph check: {}",String::from_utf8_lossy(&result.stderr)));}
        let now=Instant::now();
        let mut gains=Gains::default();
        if normalization.is_some(){gains.music_local=Gain::new(8000).map_err(err)?;}
        Ok(Self{capture_child,send_child,local_child,input,send,local,
            stream:Stream::new(gains),decoder:None,normalization,block:Block::new(),scope:Scope{frames:std::collections::VecDeque::with_capacity(SCOPE_FRAMES),cursor:0},
            graph_args:names,check:None,check_started:now,last_check:now,
            last_input:now,last_send:now,last_local:now})
    }
    pub fn can_prepare(&self)->bool{self.normalization.is_some()}
    pub fn insert_prepared(&mut self,id:u16,track:loudness_live::Track)->Result<(),String>{
        let library=self.normalization.as_mut().ok_or("live import requires normalized PCM")?;
        if usize::from(id)>=cuewire::MAX_TRACKS || library.contains_key(&id){
            return Err("prepared track ID occupied or out of range".into());
        }
        library.insert(id,track);Ok(())
    }
    pub fn active(&self)->Option<u16>{self.stream.status().slot}
    pub fn play(&mut self,id:u16,path:&std::path::Path)->Result<(),String>{
        self.stop();
        let (gain,stamp)=match self.normalization.as_ref(){
            None=>(TrackGain::UNITY,None),
            Some(library)=>{
                let track=library.get(&id).ok_or("missing analyzed track; restart normalized session")?;
                (track.plan.gain.with_local(track.local_plan.gain),Some(track.stamp))
            }
        };
        let t=self.stream.start(id,gain).map_err(err)?;
        match WavDecoder::open_checked(path,t,stamp){
            Ok(d)=>{self.decoder=Some(d);Ok(())},
            Err(e)=>{self.stream.stop();Err(err(e))}
        }
    }
    pub fn stop(&mut self){self.decoder=None;self.stream.stop();}
    pub fn gain(&mut self,name:&str,value:u16)->Result<(),String>{
        let mut g=self.stream.requested();
        let v=Gain::new(value).map_err(err)?;
        match name{"voice"=>g.voice=v,"local"=>g.music_local=v,
            "send"=>g.music_send=v,"master"=>g.master_send=v,
            _=>return Err("unknown gain".into())}
        self.stream.set_gains(g);Ok(())
    }
    pub fn normalization(&self,slot:Option<u16>)->String{
        let Some(library)=self.normalization.as_ref() else {
            return "OK normalization=off mode=pcm".into();
        };
        match slot.or(self.active()){
            None=>format!("OK normalization=on tracks={} target=-20.0LUFS local_target=-8.3LUFS",library.len()),
            Some(id)=>match library.get(&id){
                Some(t)=>format!("OK normalization=on slot={id} I={:.1}LUFS TP={:.1}dBTP gain={:+.2}dB boost_limited={} peak_limited={} local_gain={:+.2}dB local_peak_limited={} sha256={}",
                    t.measured.integrated_lufs,t.measured.true_peak_dbtp,t.plan.applied_db,
                    t.plan.boost_limited,t.plan.peak_limited,t.local_plan.applied_db,t.local_plan.peak_limited,t.sha256),
                None=>format!("ERROR cue {id} is not analyzed"),
            }
        }
    }
    pub fn scope(&self)->String{self.scope.reply()}
    pub fn gains(&self)->String{
        let g=self.stream.requested();let e=self.stream.effective();
        format!("OK pcm=experimental voice={} local={} send={} master={} effective={:.6},{:.6},{:.6},{:.6} clock={} underruns={}",
            g.voice.basis_points(),g.music_local.basis_points(),g.music_send.basis_points(),
            g.master_send.basis_points(),e[0],e[1],e[2],e[3],
            self.stream.status().clock,self.stream.status().underruns)
    }
    pub fn poll(&mut self)->Result<(),String>{
        self.capture_child.running("capture")?;self.send_child.running("send")?;self.local_child.running("local")?;
        let now=Instant::now();
        if let Some(check)=self.check.as_mut(){
            match check.0.try_wait().map_err(err)?{
                Some(s) if s.success()=>{self.check=None;self.last_check=now;},
                Some(s)=>return Err(format!("PCM graph verification failed: {s}")),
                None if now-self.check_started>Duration::from_secs(1)=>return Err("PCM graph verification timeout".into()),
                None=>{},
            }
        }else if now-self.last_check>=GRAPH_PERIOD{
            self.check=Some(Owned(graph_command("check",&self.graph_args)
                .stdout(Stdio::null()).stderr(Stdio::inherit()).spawn().map_err(err)?));
            self.check_started=now;
        }
        // Refill at most four bounded reads per poll. Backpressure
        // never lets the decoder overwrite pending music.
        for _ in 0..4{
            let Some(d)=self.decoder.as_mut() else{break;};
            match d.pump(&mut self.stream){
                Ok(Pump::Finished)=>{self.decoder=None;break;},
                Ok(Pump::Pending|Pump::Backpressure)=>break,
                Ok(Pump::Frames(_))=>{},
                Err(e)=>{self.stop();eprintln!("[cuewire] cue decoder failed: {e:?}");break;}
            }
        }
        // Do not advance the source clock until both outputs accepted
        // the previous block. A slow sink stops the experiment rather
        // than growing an application queue or silently dropping samples.
        for _ in 0..8{
            let b=&mut self.block;
            if flush(&mut self.send,&b.send[..b.frames*4],&mut b.send_offset).map_err(|e|format!("PCM send write: {e}"))?{
                self.last_send=now;
            }
            if flush(&mut self.local,&b.local[..b.frames*8],&mut b.local_offset).map_err(|e|format!("PCM local write: {e}"))?{
                self.last_local=now;
            }
            if b.pending(){break;}
            match self.input.read(&mut b.capture[b.used..]){
                Ok(0)=>return Err("PCM capture EOF".into()),
                Ok(n)=>{b.used+=n;self.last_input=now;},
                Err(e) if transient(&e)=>break,
                Err(e)=>return Err(format!("PCM capture read: {e}")),
            }
            b.encode_with_scope(&mut self.stream,&mut self.scope)?;
        }
        if now-self.last_input>STALL || now-self.last_send>STALL || now-self.last_local>STALL{
            return Err(format!("PCM transport stalled; capture_ms={} send_ms={} local_ms={} pending={} clock={}",now.duration_since(self.last_input).as_millis(),now.duration_since(self.last_send).as_millis(),now.duration_since(self.last_local).as_millis(),self.block.pending(),self.stream.status().clock));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn transport_exit_reports_role_pid_and_status(){
        let child=Command::new("sh").args(["-c","exit 1"]).spawn().unwrap();
        let mut owned=Owned(child);
        let pid=owned.0.id();
        owned.0.wait().unwrap();
        let message=owned.running("local").unwrap_err();
        assert!(message.contains("role=local"));
        assert!(message.contains(&format!("pid={pid}")));
        assert!(message.contains("exit status: 1"));
    }
    #[test]
    fn one_capture_block_produces_both_outputs_and_keeps_partial(){
        let mut b=Block::new();let mut s=Stream::new(Gains::default());
        b.capture[..4].copy_from_slice(&0.25f32.to_le_bytes());
        b.capture[4..7].copy_from_slice(&[1,2,3]);b.used=7;
        b.encode_with_scope(&mut s,&mut Scope::default()).unwrap();
        assert_eq!(b.frames,1);assert_eq!(b.used,3);
        assert_eq!(&b.capture[..3],&[1,2,3]);
        assert_eq!(f32::from_le_bytes(b.send[..4].try_into().unwrap()),0.2);
        assert_eq!(&b.local[..8],&[0;8]);
        assert_eq!(s.status().clock,1);
        assert!(b.encode_with_scope(&mut s,&mut Scope::default()).is_err());
    }
    #[test]
    fn scope_uses_signed_separate_post_limiter_branches(){
        let mut s=Scope::default();
        assert_eq!(s.reply(),"ERROR scope warming");
        let x=Output{voice_send_pre:-0.5,music_send_pre:0.25,send_attenuation:0.5,..Output::default()};
        s.push(&[x;SCOPE_FRAMES]);
        let reply=s.reply();
        let p:Vec<_>=reply.split_whitespace().collect();
        assert_eq!(&p[..3],&["OK","scope-v1","576"]);
        assert_eq!(p[3],"be800000".repeat(96));
        assert_eq!(p[4],"3e000000".repeat(96));
        assert!(reply.len()<2048);
        s.push(&[Output::default();SCOPE_FRAMES+1]);
        assert_eq!(s.frames.len(),SCOPE_FRAMES);
        assert_eq!(s.cursor,1153);
        assert_eq!(s.reply().split_whitespace().nth(3).unwrap(),"00000000".repeat(96));
    }
    #[test]
    fn partial_sink_writes_never_duplicate_bytes(){
        struct Short(Vec<u8>);
        impl Write for Short{
            fn write(&mut self,b:&[u8])->io::Result<usize>{
                let n=b.len().min(3);self.0.extend_from_slice(&b[..n]);Ok(n)
            }
            fn flush(&mut self)->io::Result<()>{Ok(())}
        }
        let mut p=Short(Vec::new());let mut i=0;
        while flush(&mut p,b"abcdefgh",&mut i).unwrap(){}
        assert_eq!(p.0,b"abcdefgh");assert_eq!(i,8);
    }
    #[test]
    fn pipe_specs_are_exact_and_raw(){
        let c=command(false,"123","cuewire.test",25,2);
        let a:Vec<_>=c.get_args().map(|x|x.to_string_lossy().into_owned()).collect();
        assert_eq!(c.get_program(),"stdbuf");
        assert_eq!(&a[..3],&["-i0","-o0","pw-play"]);
        let capture=command(true,"321","cuewire.test.capture",25,1);
        let ca:Vec<_>=capture.get_args().map(|x|x.to_string_lossy().into_owned()).collect();
        assert_eq!(&ca[..3],&["-i0","-o0","pw-record"]);
        assert!(a.contains(&"--target=123".into()));
        assert!(a.contains(&"--raw".into()));
        assert!(a.contains(&"--channel-map=stereo".into()));
        assert_eq!(a.last().unwrap(),"-");
    }
}
