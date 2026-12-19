//! Pure configuration, command generation and request validation.
//! All effects are in main.rs; no shell or default-device changes.
pub mod mixer;

pub const MAX_TRACKS: usize = 512;
pub const MAX_GROUP_MAP: usize = 32768;

use std::collections::BTreeMap;
use std::path::{Path,PathBuf};

pub const HELP: &str = r#"CueWire 0.1 — foreground PipeWire virtual microphone

Usage:
  cuewire doctor
  cuewire run --mic NODE --monitor SINK --cue N=FILE [--cue N=FILE ...] [--latency-ms 25]
  cuewire run-pcm [same options as run; experimental scoped transport]
  cuewire run-pcm-normalized [same options; explicit pre-session track analysis]
  cuewire run-e --python ABSOLUTE_PATH --mic ALSA_NODE --bridge PATH
    (from repository root; experimental E dry transport; Ctrl+C stops)
  cuewire ctl play N | toggle N | stop | status | quit | gains | gain voice/local/send/master BASIS_POINTS | normalization [N]

Terminal commands: play N, stop, status, quit. Ctrl+C / SIGTERM cleans owned nodes.
Use exact PipeWire node.name strings. Audio is not captured from system playback.
v0.1: raw microphone plus one active sound cue, with cue-only monitoring.
NumPad 0..9 can trigger cues via optional Hyprland bindings; KP_Decimal stops cues only.
Hotkeys are opt-in; CueWire never alters Hyprland configuration automatically.
Voice DSP and global Hyprland key bindings are NOT implemented in this slice.
"#;

#[derive(Debug,Clone,PartialEq,Eq)]
pub struct Config {
    pub mic: String,
    pub monitor: String,
    pub cues: BTreeMap<u16,PathBuf>,
    pub latency_ms:u32,
}

#[derive(Debug,Clone,PartialEq,Eq)]
pub enum Action { Help, Doctor, Run(Config), RunPcm(Config), RunPcmNormalized(Config), Control(Control) }

#[derive(Debug,Clone,PartialEq,Eq)]
pub enum Control { Play(u16), Toggle(u16), Tap(u16), Hotkey(u16,bool,String), Capture(bool), CapturePoll, PrepareTrack(u16,PathBuf), PreparePoll, PreparedIds, GroupMap(Vec<(Vec<String>,Vec<u16>)>), Stop, Status, Quit, Help, Gains, Scope, Gain(String,u16), Normalization(Option<u16>) }

#[derive(Debug,Clone,PartialEq,Eq)]
pub struct CommandSpec { pub program: &'static str, pub args:Vec<String> }

impl CommandSpec {
    pub fn new(program:&'static str,args:Vec<String>)->Self { Self{program,args} }
}

pub fn valid_node(node:&str)->bool {
    !node.is_empty() && node.len()<=160 &&
      node.chars().all(|c|c.is_ascii_alphanumeric()||"._-".contains(c))
}

// Compact, bounded map of registered chords to pre-analyzed legacy slots.
// Exact duplicate gestures are rejected; the router resolves shared prefixes.
pub fn parse_group_map(raw:&str)->Result<Vec<(Vec<String>,Vec<u16>)>,String>{
    if raw=="-"{return Ok(Vec::new());}
    if raw.len()>MAX_GROUP_MAP{return Err("group map too long".into());}
    let mut out:Vec<(Vec<String>,Vec<u16>)>=Vec::new();
    let mut used=[false;MAX_TRACKS];
    for item in raw.split('|'){
        let (gesture,slots)=item.split_once('=').ok_or("invalid group map")?;
        let seq:Vec<String>=gesture.split(',').map(str::to_string).collect();
        if !(1..=2).contains(&seq.len()) || seq.iter().any(|c|
            c.is_empty() || c.len()>80 || !c.bytes().all(|b|b.is_ascii_alphanumeric()||b==b'_'||b==b'+')
            || c=="KP_Decimal" || c=="SUPER+C"){
            return Err("invalid group chord".into());
        }
        if out.iter().any(|(other,_)|seq==*other){
            return Err("ambiguous group gesture".into());
        }
        let mut ids=Vec::new();
        for v in slots.split(','){
            let n=v.parse::<u16>().map_err(|_|"invalid group track ID")?;
            if usize::from(n)>=MAX_TRACKS || n.to_string()!=v{return Err("invalid group track ID".into());}
            if used[n as usize]{return Err("duplicate group slot".into());}
            used[n as usize]=true;ids.push(n);
        }
        if ids.is_empty(){return Err("empty group".into());}
        out.push((seq,ids));
        if out.len()>100{return Err("too many prepared groups".into());}
    }
    Ok(out)
}

pub fn supported_audio_path(path:&Path)->bool{
    path.extension().and_then(|x|x.to_str()).is_some_and(|s|
        include_str!("audio_extensions.txt").split_ascii_whitespace()
            .any(|ext|ext.eq_ignore_ascii_case(s)))
}

pub fn decode_prepare_path(hex:&str)->Result<PathBuf,String>{
    if hex.is_empty() || hex.len()>8192 || hex.len()%2!=0 || !hex.bytes().all(|b|b.is_ascii_hexdigit()){
        return Err("invalid prepared path encoding".into());
    }
    let bytes=(0..hex.len()).step_by(2).map(|i|u8::from_str_radix(&hex[i..i+2],16))
        .collect::<Result<Vec<_>,_>>().map_err(|_|"invalid path hex")?;
    let path=PathBuf::from(String::from_utf8(bytes).map_err(|_|"path must be UTF-8")?);
    if !path.is_absolute() || path.to_str().is_some_and(|s|s.contains('\0')) ||
        !supported_audio_path(&path){
        return Err("prepare requires an absolute supported audio path".into());
    }
    Ok(path)
}

pub fn parse_control(parts:&[String])->Result<Control,String> {
    match parts {
        [s] if s=="normalization"=>Ok(Control::Normalization(None)),
        [s,n] if s=="normalization"=>{
            let id=n.parse::<u16>().map_err(|_|"normalization needs track ID 0..511")?;
            if usize::from(id)>=MAX_TRACKS || id.to_string()!=*n{return Err("normalization needs track ID 0..511".into());}
            Ok(Control::Normalization(Some(id)))
        },
        [s] if s=="gains"=>Ok(Control::Gains),
        [s] if s=="scope"=>Ok(Control::Scope),
        [s,n,v] if s=="gain" && ["voice","local","send","master"].contains(&n.as_str())=>{
            if v.is_empty() || !v.bytes().all(|x|x.is_ascii_digit()) {return Err("gain needs basis points 0..10000".into());}
            let value=v.parse::<u16>().map_err(|_|"invalid gain")?;
            if value>10000 {return Err("gain needs basis points 0..10000".into());}
            Ok(Control::Gain(n.clone(),value))
        },
        [s,v] if s=="group-map"=>Ok(Control::GroupMap(parse_group_map(v)?)),
        [s] if s=="prepared-ids"=>Ok(Control::PreparedIds),
        [s] if s=="prepare-poll"=>Ok(Control::PreparePoll),
        [s,id,hex] if s=="prepare-track"=>{
            let n=id.parse::<u16>().map_err(|_|"invalid prepare track ID")?;
            if usize::from(n)>=MAX_TRACKS || n.to_string()!=*id{return Err("invalid prepare track ID".into());}
            Ok(Control::PrepareTrack(n,decode_prepare_path(hex)?))
        },
        [s] if s=="capture-poll"=>Ok(Control::CapturePoll),
        [s,v] if s=="capture" && (v=="on" || v=="off")=>Ok(Control::Capture(v=="on")),
        [s,n,mode,chord] if s=="hotkey"=>{
            let id=n.parse::<u16>().map_err(|_|"invalid hotkey slot")?;
            if n.len()!=1 || id>9 || (mode!="single" && mode!="double") ||
               chord.is_empty() || chord.len()>80 ||
               !chord.bytes().all(|c|c.is_ascii_alphanumeric() || c==b'_' || c==b'+'){
                return Err("invalid hotkey".into());
            }
            Ok(Control::Hotkey(id,mode=="double",chord.clone()))
        },
        [s] if s=="stop"=>Ok(Control::Stop),
        [s] if s=="status"=>Ok(Control::Status),
        [s] if s=="quit"=>Ok(Control::Quit),
        [s] if s=="help"=>Ok(Control::Help),
        [s,n] if s=="play" || s=="toggle" || s=="tap"=>{
            let id=n.parse::<u16>().map_err(|_|"play needs integer 0..9".to_string())?;
            if id>9 {return Err("play needs integer 0..9".into());}
            Ok(if s=="play" { Control::Play(id) } else if s=="tap" { Control::Tap(id) } else { Control::Toggle(id) })
        }
        _=>Err("expected: play N, toggle N, stop, status, quit, or help".into())
    }
}

pub fn parse(args:&[String])->Result<Action,String>{
    let (cmd,tail)=args.split_first().ok_or("missing command; see --help")?;
    match cmd.as_str(){
        "-h"|"--help"|"help" if tail.is_empty()=>Ok(Action::Help),
        "doctor" if tail.is_empty()=>Ok(Action::Doctor),
        "ctl"=>Ok(Action::Control(parse_control(tail)?)),
        "run"|"run-pcm"|"run-pcm-normalized"=>{
            let(mut mic,mut monitor)=(None,None);
            let mut cues=BTreeMap::new();
            let mut latency_ms=25;
            let mut i=0;
            while i<tail.len(){
                let flag=tail[i].as_str();
                if !["--mic","--monitor","--cue","--latency-ms"].contains(&flag){
                    return Err(format!("unknown option {flag}"));
                }
                let val=tail.get(i+1).ok_or_else(||format!("{flag} requires value"))?;
                match flag{
                    "--mic"=>{if mic.replace(val.clone()).is_some(){return Err("duplicate --mic".into());}}
                    "--monitor"=>{if monitor.replace(val.clone()).is_some(){return Err("duplicate --monitor".into());}}
                    "--cue"=>{
                        let(n,path)=val.split_once('=').ok_or("cue needs N=FILE")?;
                        let id=n.parse::<u16>().map_err(|_|"track ID needs 0..511")?;
                        if usize::from(id)>=MAX_TRACKS || id.to_string()!=n || path.is_empty(){
                            return Err("cue needs nonempty N=FILE with N in 0..511".into());
                        }
                        if cues.insert(id,PathBuf::from(path)).is_some(){
                            return Err(format!("duplicate cue {id}"));
                        }
                    }
                    "--latency-ms"=>{
                        latency_ms=val.parse::<u32>().map_err(|_|"invalid latency-ms")?;
                        if !(5..=150).contains(&latency_ms){
                            return Err("latency-ms must be 5..150".into());
                        }
                    }
                    _=>unreachable!()
                }
                i+=2;
            }
            let mic:String=mic.ok_or("run requires --mic exact node.name")?;
            let monitor:String=monitor.ok_or("run requires --monitor exact node.name")?;
            if !valid_node(&mic)||!valid_node(&monitor){
                return Err("device node names allow ASCII alphanumerics, dot, dash and underscore only".into());
            }
            if cues.is_empty() && cmd!="run-pcm-normalized"{return Err("run needs at least one --cue N=FILE".into());}
            let config=Config{mic,monitor,cues,latency_ms};
            Ok(match cmd.as_str(){
                "run-pcm"=>Action::RunPcm(config),
                "run-pcm-normalized"=>Action::RunPcmNormalized(config),
                _=>Action::Run(config),
            })
        }
        _=>Err("unknown command; see --help".into())
    }
}

pub fn socket_path()->Result<PathBuf,String>{
    let dir=std::env::var_os("XDG_RUNTIME_DIR").ok_or("XDG_RUNTIME_DIR is required")?;
    let dir=PathBuf::from(dir);
    if !dir.is_absolute()||!dir.is_dir(){
        return Err("XDG_RUNTIME_DIR must be an existing absolute directory".into());
    }
    Ok(dir.join("cuewire-v0.1.sock"))
}

pub fn mix_name(pid:u32)->String{format!("cuewire.mix.{pid}")}
pub fn source_name(pid:u32)->String{format!("cuewire.microphone.{pid}")}

pub fn bridge_command(pid:u32,latency_ms:u32)->CommandSpec{
    let sink_props=format!(
      r#"{{"node.name":"{}","node.description":"CueWire Input","media.class":"Audio/Sink","audio.position":["MONO"],"node.autoconnect":false}}"#,
      mix_name(pid)
    );
    let source_props=format!(
      r#"{{"node.name":"{}","node.description":"CueWire Microphone","media.class":"Audio/Source","audio.position":["MONO"],"node.autoconnect":false}}"#,
      source_name(pid)
    );
    CommandSpec::new("pw-loopback",vec![
        "-n".into(),format!("cuewire.bridge.{pid}"),
        "-c".into(),"1".into(),"-m".into(),"[ MONO ]".into(),
        "-l".into(),latency_ms.to_string(),
        "-i".into(),sink_props,"-o".into(),source_props
    ])
}

pub fn voice_command(c:&Config,pid:u32)->CommandSpec{
    let capture=format!(
      r#"{{"node.name":"cuewire.capture.{pid}","target.object":"{}","node.dont-reconnect":true,"node.passive":true,"stream.dont-remix":true}}"#,
      c.mic
    );
    let playback=format!(
      r#"{{"node.name":"cuewire.voice.{pid}","target.object":"{}","node.dont-reconnect":true,"stream.dont-remix":true}}"#,
      mix_name(pid)
    );
    CommandSpec::new("pw-loopback",vec![
        "-n".into(),format!("cuewire.voice-loop.{pid}"),
        "-c".into(),"1".into(),"-m".into(),"[ MONO ]".into(),
        "-l".into(),c.latency_ms.to_string(),
        "-C".into(),c.mic.clone(),"-P".into(),mix_name(pid),
        "-i".into(),capture,"-o".into(),playback
    ])
}

pub fn cue_command(target:&str,file:&Path)->CommandSpec{
    CommandSpec::new("pw-play",vec![format!("--target={target}"),
                                  file.to_string_lossy().into_owned()])
}

#[cfg(test)]
mod tests{
    use super::*;
    fn a(items:&[&str])->Vec<String>{items.iter().map(|s|s.to_string()).collect()}
    fn config()->Config{
        Config{
            mic:"alsa_input.usb-Anlya.cn_MICAudio-97i_08613544166503-00.mono-fallback".into(),
            monitor:"bluez_output.28_7C_0F_6D_57_51.1".into(),
            cues:BTreeMap::from([(1,PathBuf::from("/tmp/one.wav"))]),
            latency_ms:25
        }
    }

    #[test] fn prepare_path_protocol_is_bounded_and_unicode_safe(){
        let path="/data/Музыка/Песня.WAV";
        let hex=path.as_bytes().iter().map(|b|format!("{b:02x}")).collect::<String>();
        assert_eq!(decode_prepare_path(&hex).unwrap(),PathBuf::from(path));
        assert_eq!(parse_control(&["prepare-track".into(),"511".into(),hex.clone()]).unwrap(),Control::PrepareTrack(511,PathBuf::from(path)));
        assert!(parse_control(&["prepare-track".into(),"512".into(),hex]).is_err());
        assert_eq!(decode_prepare_path("2f782e6d7033").unwrap(),PathBuf::from("/x.mp3"));
        for bad in ["","ff","2f00","612e776176","2f782e747874","abc","../../x.wav"]{
            assert!(decode_prepare_path(bad).is_err(),"{bad}");
        }
    }
    #[test] fn group_track_ids_are_decimal_and_bounded(){
        assert_eq!(parse_group_map("KP_1=0,10,511").unwrap(),vec![(vec!["KP_1".to_string()],vec![0,10,511])]);
        for invalid in ["KP_1=512","KP_1=01","KP_1=1,1","KP_1=0,","KP_1=10|KP_2=10"]{
            assert!(parse_group_map(invalid).is_err(),"{invalid}");
        }
        let slots=(0..MAX_TRACKS).map(|n|n.to_string()).collect::<Vec<_>>().join(",");
        assert_eq!(parse_group_map(&format!("KP_1={slots}")).unwrap()[0].1.len(),MAX_TRACKS);
    }
    #[test] fn parses_user_config(){
        let Action::Run(c)=parse(&a(&[
            "run","--mic","alsa_input.usb-mic","--monitor","bluez_output.headset.1",
            "--cue","0=/tmp/z.wav","--cue","1=/tmp/a.wav","--cue","9=/tmp/b.wav","--latency-ms","20"
        ])).unwrap() else {panic!("expected run")};
        assert_eq!(c.latency_ms,20);
        assert_eq!(c.cues.len(),3);
        assert!(c.cues.contains_key(&0));
    }
    #[test] fn normalized_empty_start_and_supported_formats(){
        assert!(matches!(parse(&a(&["run-pcm-normalized","--mic","a","--monitor","b"])),
            Ok(Action::RunPcmNormalized(c)) if c.cues.is_empty()));
        assert!(parse(&a(&["run-pcm","--mic","a","--monitor","b"])).is_err());
        assert_eq!(parse_control(&a(&["prepared-ids"])).unwrap(),Control::PreparedIds);
        for ext in include_str!("audio_extensions.txt").split_ascii_whitespace(){
            let name=format!("/tmp/test.{}",ext.to_ascii_uppercase());
            assert!(supported_audio_path(Path::new(&name)));
        }
        for ext in ["m3u8","pls","ffconcat","part","wav.bak"]{
            assert!(!supported_audio_path(Path::new(&format!("/tmp/test.{ext}"))));
        }
    }
    #[test] fn requires_cues_and_rejects_unknown_args(){
        assert!(parse(&a(&["run","--mic","a","--monitor","b"])).is_err());
        assert!(parse(&a(&["run","--mic","a","--monitor","b","--cue","1=x","--bad","z"])).is_err());
    }
    #[test] fn rejects_duplicate_control_params(){
        assert!(parse(&a(&["run","--mic","a","--mic","b","--monitor","c","--cue","1=x"])).is_err());
        assert!(parse(&a(&["run","--mic","a","--monitor","b","--cue","1=x","--cue","1=y"])).is_err());
    }
    #[test] fn node_values_cannot_inject_shell_or_json(){
        for bad in ["x;rm","a b","","../foo","x\nb","x,$(date)","x'"]{
            assert!(!valid_node(bad),"{bad:?}");
        }
        assert!(valid_node(&config().mic));
        assert!(valid_node(&config().monitor));
    }
    #[test] fn bridge_exposes_explicit_virtual_sink_and_source(){
        let cmd=bridge_command(123,25);
        assert_eq!(cmd.program,"pw-loopback");
        assert!(cmd.args.iter().any(|x|x.contains("Audio/Sink")));
        assert!(cmd.args.iter().any(|x|x.contains("Audio/Source")));
        assert!(!cmd.args.iter().any(|x|x.contains("set-default")));
    }
    #[test] fn voice_route_is_pinned_and_no_monitor_capture(){
        let cmd=voice_command(&config(),123);
        assert!(cmd.args.contains(&config().mic));
        assert!(cmd.args.contains(&mix_name(123)));
        assert!(cmd.args.iter().any(|x|x.contains("node.dont-reconnect")));
        assert!(!cmd.args.iter().any(|x|x.contains("stream.capture.sink")));
    }
    #[test] fn cue_file_with_spaces_passes_as_single_argument(){
        let x=cue_command("cuewire.mix.123",Path::new("/tmp/sound sample.wav"));
        assert_eq!(x.args,vec!["--target=cuewire.mix.123","/tmp/sound sample.wav"]);
    }
    #[test] fn control_protocol_is_bounded(){
        assert_eq!(parse_control(&a(&["play","3"])),Ok(Control::Play(3)));
        assert_eq!(parse_control(&a(&["play","0"])),Ok(Control::Play(0)));
        assert_eq!(parse_control(&a(&["toggle","4"])),Ok(Control::Toggle(4)));
        assert_eq!(parse_control(&a(&["tap","4"])),Ok(Control::Tap(4)));
        assert_eq!(parse_control(&a(&["capture","on"])),Ok(Control::Capture(true)));
        assert_eq!(parse_control(&a(&["capture","off"])),Ok(Control::Capture(false)));
        assert_eq!(parse_control(&a(&["capture-poll"])),Ok(Control::CapturePoll));
        assert_eq!(parse_control(&a(&["hotkey","4","single","KP_7"])),Ok(Control::Hotkey(4,false,"KP_7".into())));
        assert!(parse_control(&a(&["hotkey","4","single","KP_7;quit"])).is_err());
        assert!(parse_control(&a(&["capture","maybe"])).is_err());
        assert!(parse_control(&a(&["tap","10"])).is_err());
        assert!(parse_control(&a(&["toggle","10"])).is_err());
        assert!(parse_control(&a(&["play","10"])).is_err());
        assert!(parse_control(&a(&["quit","extra"])).is_err());
        assert_eq!(parse_control(&a(&["stop"])),Ok(Control::Stop));
    }
    #[test] fn pcm_mode_and_gain_protocol_are_explicit(){
        let Action::RunPcm(c)=parse(&a(&["run-pcm","--mic","a","--monitor","b","--cue","4=x"])).unwrap() else {panic!("expected PCM mode")};
        assert_eq!(c.latency_ms,25);
        assert_eq!(parse_control(&a(&["gains"])),Ok(Control::Gains));
        assert_eq!(parse_control(&a(&["scope"])),Ok(Control::Scope));
        assert_eq!(parse_control(&a(&["gain","local","5000"])),Ok(Control::Gain("local".into(),5000)));
        for invalid in [a(&["gain","voice","10001"]),a(&["gain","voice","-1"]),
                        a(&["gain","os","50"]),a(&["gain","voice","0.5"]),
                        a(&["gain","master","50","quit"])] {
            assert!(parse_control(&invalid).is_err());
        }
    }
    #[test] fn normalization_mode_and_query_are_explicit(){
        assert!(matches!(parse(&a(&["run-pcm-normalized","--mic","a","--monitor","b","--cue","4=x"])),Ok(Action::RunPcmNormalized(_))));
        assert_eq!(parse_control(&a(&["normalization"])),Ok(Control::Normalization(None)));
        assert_eq!(parse_control(&a(&["normalization","4"])),Ok(Control::Normalization(Some(4))));
        assert_eq!(parse_control(&a(&["normalization","511"])),Ok(Control::Normalization(Some(511))));
        assert!(parse_control(&a(&["normalization","512"])).is_err());
        assert!(parse_control(&a(&["normalization","4","extra"])).is_err());
    }
    #[test] fn rejects_out_of_range_latency(){
        for bad in ["0","4","151","10000","NaN"]{
            assert!(parse(&a(&["run","--mic","a","--monitor","b","--cue","1=x","--latency-ms",bad])).is_err());
        }
    }
    #[test] fn default_commands_never_touch_hyprland_or_system_services(){
        let c=bridge_command(4,25);
        assert!(!c.args.iter().any(|x|x.contains("hyprctl")||x.contains("systemctl")||x.contains("pactl")));
    }
}
