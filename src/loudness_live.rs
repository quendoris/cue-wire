//! Explicit pre-session and requested live track loudness/true-peak analysis.
//! No changes to original audio and no automatic scan. Private opt-in
//! measurement cache for already inspected tracks; plans are always recomputed.
use cuewire::{Config,mixer::{normalization::{self,Measurement,Plan},
    wav_stream::{self,FileStamp}}};
use std::{collections::BTreeMap,fs::{self,File,OpenOptions},io::{Read,Seek,SeekFrom,Write},
    os::unix::fs::{MetadataExt,OpenOptionsExt,PermissionsExt},path::{Path,PathBuf},
    process::{Command,Stdio},sync::{OnceLock,atomic::{AtomicU64,Ordering}},time::Instant};

pub type Library=BTreeMap<u16,Track>;
pub struct Track {
    pub stamp:FileStamp,
    pub sha256:String,
    pub measured:Measurement,
    pub plan:Plan,
    pub local_plan:Plan,
}
fn err(e:impl std::fmt::Debug)->String {format!("{e:?}")}

/// FFmpeg ebur128 prints one-decimal summary values. Read only the
/// final summary, not the initial empty summary or per-frame logs.
fn parse_summary(s:&str)->Result<Measurement,String>{
    let (_,summary)=s.rsplit_once("Summary:").ok_or("missing EBU summary")?;
    let mut section=0;
    let (mut loudness,mut peak)=(None,None);
    for line in summary.lines().map(str::trim){
        if line=="Integrated loudness:" {section=1;continue;}
        if line=="True peak:" {section=2;continue;}
        if line=="Loudness range:" {section=0;continue;}
        let expected=match section {1=>("I:","LUFS",&mut loudness),
            2=>("Peak:","dBFS",&mut peak),_=>continue};
        if let Some(value)=line.strip_prefix(expected.0){
            let v:Vec<_>=value.split_whitespace().collect();
            if v.len()!=2 || v[1]!=expected.1 || expected.2.is_some(){
                return Err("malformed or duplicate EBU measurement".into());
            }
            *expected.2=Some(v[0].parse::<f64>().map_err(err)?);
        }
    }
    let integrated_lufs=loudness.ok_or("missing integrated loudness")?;
    let true_peak_dbtp=peak.ok_or("missing true peak")?;
    // EBU absolute gate is -70 LUFS. FFmpeg also uses -70.0 as
    // its empty measurement sentinel. Refuse ambiguous/silent tracks.
    if !integrated_lufs.is_finite() || integrated_lufs<=-70.0
        || !true_peak_dbtp.is_finite(){
        return Err("no supported gated loudness measurement".into());
    }
    Ok(Measurement{integrated_lufs,true_peak_dbtp})
}
fn timed(program:&str,seconds:&str,low_priority:bool)->Command{
    let mut c=if low_priority{let mut c=Command::new("nice");c.args(["-n","10","timeout"]);c}else{Command::new("timeout")};
    c.args(["--signal=TERM","--kill-after=2s",seconds,program]);
    c.env("LC_ALL","C");
    c
}
fn valid_hash(s:&str)->bool{
    s.len()==64 && s.bytes().all(|b|b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}
fn hash_open(file:&mut File,low_priority:bool)->Result<String,String>{
    file.seek(SeekFrom::Start(0)).map_err(err)?;
    let hash=timed("sha256sum","60s",low_priority).stdin(Stdio::from(file.try_clone().map_err(err)?))
        .output().map_err(err)?;
    if !hash.status.success(){return Err("SHA-256 failed or timed out".into());}
    let hash=String::from_utf8(hash.stdout).map_err(err)?;
    let sha256=hash.split_whitespace().next().ok_or("missing SHA-256")?.to_string();
    if !valid_hash(&sha256){return Err("invalid SHA-256".into());}
    Ok(sha256)
}
fn track(stamp:FileStamp,sha256:String,measured:Measurement)->Result<Track,String>{
    if !valid_hash(&sha256) || !measured.integrated_lufs.is_finite()
        || measured.integrated_lufs<=-70.0 || !measured.true_peak_dbtp.is_finite(){
        return Err("invalid cached measurement".into());
    }
    // Preserve the exact existing normalization, including decimal margin.
    let margin=Measurement{true_peak_dbtp:measured.true_peak_dbtp+0.1,..measured};
    let plan=normalization::plan(margin).map_err(err)?;
    let local_plan=normalization::plan_local(margin).map_err(err)?;
    Ok(Track{stamp,sha256,measured,plan,local_plan})
}
struct Cache { root:PathBuf, identity:String, uid:u32, verify:bool }
static CACHE:OnceLock<Option<Cache>>=OnceLock::new();
static CACHE_TEMP:AtomicU64=AtomicU64::new(0);
unsafe extern "C" {fn getuid()->u32;}
impl Cache {
    fn new(root:PathBuf)->Result<Self,String>{
        let uid=unsafe{getuid()};
        let m=fs::symlink_metadata(&root).map_err(err)?;
        if !root.is_absolute() || !m.is_dir() || m.uid()!=uid || m.permissions().mode()&0o777!=0o700{
            return Err("unsafe loudness cache directory".into());
        }
        // Own executable hash invalidates any measurement algorithm change.
        // The FFmpeg build/version and actual executable stamp invalidate
        // upgrades separately. Cache can be disabled by removing the env flag.
        let mut exe=File::open(std::env::current_exe().map_err(err)?).map_err(err)?;
        let engine=hash_open(&mut exe,false)?;
        let version=timed("ffmpeg","5s",false).arg("-version").output().map_err(err)?;
        if !version.status.success() || version.stdout.is_empty() || version.stdout.len()>16384{
            return Err("unable to fingerprint FFmpeg".into());
        }
        let ffmpeg=std::env::split_paths(&std::env::var_os("PATH").ok_or("PATH missing")?)
            .map(|p|p.join("ffmpeg")).find(|p|p.is_file()).ok_or("FFmpeg missing")?;
        let ff_stamp=FileStamp::of(&File::open(ffmpeg).map_err(err)?).map_err(err)?.cache_key();
        let version_hex:String=version.stdout.iter().map(|b|format!("{b:02x}")).collect::<Vec<_>>().join("");
        Ok(Self{root,identity:format!("CW-LUFS-1 {engine} {ff_stamp} {version_hex}"),uid,
            verify:std::env::var_os("CUEWIRE_VERIFY_LOUDNESS_CACHE").is_some()})
    }
    fn entry(&self,stamp:FileStamp)->PathBuf{self.root.join(stamp.cache_key())}
    fn read(&self,stamp:FileStamp)->Option<Track>{
        let path=self.entry(stamp);
        let mut f=wav_stream::open_regular(&path).ok()?;
        let m=f.metadata().ok()?;
        if m.uid()!=self.uid || m.permissions().mode()&0o777!=0o600 || m.len()>65536{return None;}
        let mut raw=String::new();
        Read::by_ref(&mut f).take(65537).read_to_string(&mut raw).ok()?;
        let mut lines=raw.lines();
        if lines.next()?!=self.identity.as_str() || lines.next()?!=stamp.cache_key().as_str(){return None;}
        let sha=lines.next()?.to_string();
        let i=lines.next()?.parse::<f64>().ok()?;
        let p=lines.next()?.parse::<f64>().ok()?;
        if lines.next().is_some(){return None;}
        track(stamp,sha,Measurement{integrated_lufs:i,true_peak_dbtp:p}).ok()
    }
    fn write(&self,t:&Track)->Result<(),String>{
        let tmp=self.root.join(format!(".tmp-{}-{}",std::process::id(),
            CACHE_TEMP.fetch_add(1,Ordering::Relaxed)));
        let mut f=OpenOptions::new().write(true).create_new(true).mode(0o600).open(&tmp).map_err(err)?;
        let result=(||{
            writeln!(f,"{}\n{}\n{}\n{}\n{}",self.identity,t.stamp.cache_key(),
                t.sha256,t.measured.integrated_lufs,t.measured.true_peak_dbtp).map_err(err)?;
            f.sync_all().map_err(err)?;
            fs::rename(&tmp,self.entry(t.stamp)).map_err(err)
        })();
        if result.is_err(){let _=fs::remove_file(tmp);}
        result
    }
}
fn cache()->Option<&'static Cache>{
    CACHE.get_or_init(||{
        let root=PathBuf::from(std::env::var_os("CUEWIRE_LOUDNESS_CACHE")?);
        match Cache::new(root){
            Ok(c)=>Some(c),
            Err(e)=>{eprintln!("[cuewire] loudness cache disabled: {e}");None}
        }
    }).as_ref()
}
fn analyze(path:&Path)->Result<Track,String>{analyze_with_priority(path,false)}
pub(crate) fn analyze_live(path:&Path)->Result<Track,String>{analyze_with_priority(path,true)}
fn analyze_with_priority(path:&Path,low_priority:bool)->Result<Track,String>{
    let started=Instant::now();
    let mut file=wav_stream::open_regular(path).map_err(err)?;
    let stamp=FileStamp::of(&file).map_err(err)?;
    let (fmt,args)=wav_stream::audio_args(path,&mut file).map_err(err)?;
    if fmt.is_some_and(|f| f.frames*1000 < u64::from(f.rate)*400) {
        return Err("track shorter than the 400ms loudness gate".into());
    }
    let cached=cache();
    let mut verified_hash=None;
    if let Some(c)=cached{
        if let Some(t)=c.read(stamp){
            // Fast path relies on Linux file identity and ctime/mtime.
            // Optional strict mode rehashes source contents on every hit.
            let valid=if c.verify{
                let hash=hash_open(&mut file,low_priority)?;
                let matched=hash==t.sha256;
                verified_hash=Some(hash);
                matched
            }else{true};
            if FileStamp::of(&file).map_err(err)?!=stamp{
                return Err("source changed during cache validation".into());
            }
            if valid{
                eprintln!("[cuewire] loudness cache HIT verification={} elapsed_ms={}",
                    if c.verify{"sha256"}else{"file-stamp"},started.elapsed().as_millis());
                return Ok(t);
            }
        }
    }
    let sha256=match verified_hash{Some(hash)=>hash,None=>hash_open(&mut file,low_priority)?};
    file.seek(SeekFrom::Start(0)).map_err(err)?;
    let filter_index=args.iter().position(|a|*a=="-af").ok_or("missing playback filter")?;
    let filter=format!("{},aformat=sample_fmts=flt,ebur128=peak=true:framelog=verbose",
        args[filter_index+1]);
    let mut c=timed("ffmpeg","120s",low_priority);
    c.args(&args[..filter_index])
        .args(["-af",&filter,"-ac","2","-ar","48000","-c:a","pcm_f32le",
               "-nostats","-loglevel","info","-f","null","-"]);
    let output=c.stdin(Stdio::from(file.try_clone().map_err(err)?))
        .output().map_err(err)?;
    if !output.status.success(){return Err("loudness analyzer failed or timed out".into());}
    let measured=parse_summary(&String::from_utf8_lossy(&output.stderr))?;
    if FileStamp::of(&file).map_err(err)?!=stamp{
        return Err("source changed during analysis".into());
    }
    let t=track(stamp,sha256,measured)?;
    if let Some(c)=cached {
        if let Err(e)=c.write(&t){eprintln!("[cuewire] loudness cache write skipped: {e}");}
    }
    eprintln!("[cuewire] loudness cache MISS elapsed_ms={}",started.elapsed().as_millis());
    Ok(t)
}
// Managed startup must never run a per-track hash or FFmpeg decoder.
// Strict verification, a cache miss or an invalid entry all go through the
// existing live importer at low priority, with the same validation as before.
fn startup_hit(c:&Cache,path:&Path)->Option<Track>{
    if c.verify{return None;}
    let mut file=wav_stream::open_regular(path).ok()?;
    let stamp=FileStamp::of(&file).ok()?;
    let t=c.read(stamp)?;
    let (fmt,_)=wav_stream::audio_args(path,&mut file).ok()?;
    if fmt.is_some_and(|f| f.frames*1000 < u64::from(f.rate)*400)
        || FileStamp::of(&file).ok()?!=stamp{return None;}
    Some(t)
}
pub fn prepare(config:&Config)->Result<Library,String>{
    let started=Instant::now();
    let mut library=Library::new();
    let defer=std::env::var_os("CUEWIRE_DEFER_ANALYSIS").as_deref()==Some(std::ffi::OsStr::new("1"));
    for (id,path) in &config.cues{
        if crate::INTERRUPTED.load(std::sync::atomic::Ordering::SeqCst){
            return Err("analysis interrupted".into());
        }
        if defer{
            if let Some(t)=cache().and_then(|c|startup_hit(c,path)){
                library.insert(*id,t);
                eprintln!("[cuewire] loudness cache HIT startup cue={id}");
            }else{
                eprintln!("[cuewire] deferred analysis cue={id}");
            }
            continue;
        }
        let t=match analyze(path){
            Ok(t)=>t,
            Err(e)=>{
                // A failed import must neither kill the mic nor play without a plan.
                eprintln!("[cuewire] rejected cue {id}: {e}");
                continue;
            }
        };
        eprintln!("[cuewire] cue {id}: I={:.1} LUFS TP={:.1} dBTP gain={:+.1} dB SHA256={}",
            t.measured.integrated_lufs,t.measured.true_peak_dbtp,t.plan.applied_db,t.sha256);
        eprintln!("[cuewire] cue {id}: local gain={:+.1} dB; predicted={:.1} LUFS target=-8.3 LUFS peak_limited={} boost_limited={}; send stereo proxy={:.1} LUFS peak_limited={} boost_limited={}",
            t.local_plan.applied_db,t.measured.integrated_lufs+t.local_plan.applied_db,
            t.local_plan.peak_limited,t.local_plan.boost_limited,
            t.measured.integrated_lufs+t.plan.applied_db,t.plan.peak_limited,t.plan.boost_limited);
        library.insert(*id,t);
    }
    eprintln!("[cuewire] loudness startup tracks={} elapsed_ms={}",library.len(),started.elapsed().as_millis());
    Ok(library)
}
#[cfg(test)]
mod tests{
    use super::*;
    const EXAMPLE:&str="Summary:\n Integrated loudness:\n I: -70.0 LUFS\n True peak:\n Peak: -inf dBFS\n\
Summary:\n Integrated loudness:\n I: -12.3 LUFS\n Threshold: -22.3 LUFS\n Loudness range:\n LRA: 4.0 LU\n True peak:\n Peak: -0.2 dBFS\n";
    #[test]
    fn cache_roundtrip_invalidation_and_corruption(){
        let root=std::env::temp_dir().join(format!("cuewire-test-cache-{}-{}",
            std::process::id(),CACHE_TEMP.fetch_add(1,Ordering::Relaxed)));
        fs::create_dir(&root).unwrap();
        fs::set_permissions(&root,fs::Permissions::from_mode(0o700)).unwrap();
        struct Temp(PathBuf);
        impl Drop for Temp{fn drop(&mut self){let _=fs::remove_dir_all(&self.0);}}
        let _cleanup=Temp(root.clone());
        let path=root.join("source.flac");
        fs::write(&path,b"source contents").unwrap();
        let file=File::open(&path).unwrap();
        let stamp=FileStamp::of(&file).unwrap();
        let mut c=Cache{root,identity:"test-analyzer-A".into(),uid:unsafe{getuid()},verify:false};
        let measured=Measurement{integrated_lufs:-12.3,true_peak_dbtp:-0.2};
        let original=track(stamp,"a".repeat(64),measured).unwrap();
        assert!(c.read(stamp).is_none());
        c.write(&original).unwrap();
        let hit=startup_hit(&c,&path).unwrap();
        c.verify=true;
        assert!(startup_hit(&c,&path).is_none());
        c.verify=false;
        assert_eq!(hit.measured,original.measured);
        assert_eq!(hit.sha256,original.sha256);
        assert_eq!(hit.plan,original.plan);
        assert_eq!(hit.local_plan,original.local_plan);
        c.identity="test-analyzer-B".into();
        assert!(c.read(stamp).is_none());
        c.identity="test-analyzer-A".into();
        fs::write(c.entry(stamp),b"bad record").unwrap();
        assert!(c.read(stamp).is_none());
        c.write(&original).unwrap();
        fs::write(&path,b"changed source contents").unwrap();
        let changed=FileStamp::of(&file).unwrap();
        assert_ne!(stamp,changed);
        assert!(c.read(changed).is_none());
        assert!(startup_hit(&c,&path).is_none());
    }
    #[test]
    fn reads_final_summary_and_units(){
        assert_eq!(parse_summary(EXAMPLE).unwrap(),Measurement{
            integrated_lufs:-12.3,true_peak_dbtp:-0.2});
        assert!(parse_summary(&EXAMPLE.replace("Peak: -0.2 dBFS","Peak: -0.2 LUFS")).is_err());
    }
    #[test]
    fn refuses_silence_missing_and_nonfinite(){
        for bad in ["", "Summary:\n I: -20 LUFS",
            "Summary:\n Integrated loudness:\n I: -70.0 LUFS\n True peak:\n Peak: -inf dBFS",
            "Summary:\n Integrated loudness:\n I: NaN LUFS\n True peak:\n Peak: 0 dBFS"]{
            assert!(parse_summary(bad).is_err());
        }
    }
    #[test]
    #[ignore = "requires local FFmpeg and coreutils"]
    fn real_analyzer_preserves_channel_policy_and_bounds(){
        use std::io::Write;
        use std::sync::atomic::{AtomicU64,Ordering};
        static NEXT:AtomicU64=AtomicU64::new(0);
        struct Temp(std::path::PathBuf);
        impl Drop for Temp {fn drop(&mut self){let _=std::fs::remove_file(&self.0);}}
        fn fixture(rate:u32,ch:u16,amp:f64)->Temp{
            let p=Temp(std::env::temp_dir().join(format!("cuewire-lufs-{}-{}.wav",
                std::process::id(),NEXT.fetch_add(1,Ordering::Relaxed))));
            let mut f=std::fs::OpenOptions::new().write(true).create_new(true).open(&p.0).unwrap();
            let frames=rate*2;
            let bytes=frames*u32::from(ch)*2;
            f.write_all(b"RIFF").unwrap();
            f.write_all(&(36+bytes).to_le_bytes()).unwrap();
            f.write_all(b"WAVEfmt ").unwrap();
            f.write_all(&16u32.to_le_bytes()).unwrap();
            f.write_all(&1u16.to_le_bytes()).unwrap();
            f.write_all(&ch.to_le_bytes()).unwrap();
            f.write_all(&rate.to_le_bytes()).unwrap();
            f.write_all(&(rate*u32::from(ch)*2).to_le_bytes()).unwrap();
            f.write_all(&(ch*2).to_le_bytes()).unwrap();
            f.write_all(&16u16.to_le_bytes()).unwrap();
            f.write_all(b"data").unwrap();
            f.write_all(&bytes.to_le_bytes()).unwrap();
            for i in 0..frames {
                let x=(32767.*amp*(std::f64::consts::TAU*1000.*f64::from(i)/f64::from(rate)).sin()).round() as i16;
                for _ in 0..ch{f.write_all(&x.to_le_bytes()).unwrap();}
            }
            p
        }
        for (rate,ch) in [(44100,1),(48000,2),(96000,2)]{
            let a=fixture(rate,ch,0.5);
            let b=fixture(rate,ch,0.125);
            let x=analyze(&a.0).unwrap();
            let y=analyze(&b.0).unwrap();
            assert_eq!(x.sha256.len(),64);
            assert_ne!(x.sha256,y.sha256);
            // These intervals are for external decimal LUFS measurement
            // and integer sample quantization, not exact framing.
            let difference=x.measured.integrated_lufs-y.measured.integrated_lufs;
            assert!((12.0..=12.2).contains(&difference));
            for t in [&x,&y]{
                assert_eq!(t.plan.applied_db,t.plan.desired_db);
                assert!(t.plan.applied_db<=0.);
                assert!(t.measured.true_peak_dbtp+0.1+t.plan.applied_db<=-3.);
            }
            let silence=fixture(rate,ch,0.);
            assert!(analyze(&silence.0).is_err());
            let mut file=std::fs::OpenOptions::new().append(true).open(&a.0).unwrap();
            file.write_all(&[0]).unwrap();
            assert_ne!(FileStamp::of(&file).unwrap(),x.stamp);
        }
    }
    #[test]
    fn unavailable_track_does_not_prevent_microphone_start(){
        let mut config=Config{mic:"mic".into(),monitor:"sink".into(),
            cues:BTreeMap::new(),latency_ms:25};
        config.cues.insert(9,PathBuf::from("/dev/null/invalid.mp3"));
        assert!(prepare(&config).unwrap().is_empty());
    }
    #[test]
    #[ignore = "requires FFmpeg with fd, flac, mp3, aac and opus, and coreutils"]
    fn real_compressed_audio_analysis_and_decode(){
        struct Folder(PathBuf);
        impl Drop for Folder{fn drop(&mut self){let _=fs::remove_dir_all(&self.0);}}
        let path=std::env::temp_dir().join(format!("cuewire-audio-{}",std::process::id()));
        fs::create_dir(&path).unwrap();
        let folder=Folder(path);
        for ext in ["flac","mp3","m4a","opus"]{
            let path=folder.0.join(format!("noise.{ext}"));
            assert!(Command::new("ffmpeg").args(["-v","error","-nostdin","-f","lavfi","-i",
                "anoisesrc=duration=0.65:seed=23:amplitude=0.1"]).arg(&path).status().unwrap().success());
            let track=analyze_live(&path).unwrap();
            assert!(track.measured.integrated_lufs.is_finite());
            let mut input=wav_stream::open_regular(&path).unwrap();
            let (_,args)=wav_stream::audio_args(&path,&mut input).unwrap();
            let decoded=Command::new("ffmpeg").args(args).stdin(Stdio::from(input)).output().unwrap();
            assert!(decoded.status.success() && decoded.stdout.len()>19200*8);
            assert_eq!(decoded.stdout.len()%8,0);
        }
    }
    #[test]
    fn duplicate_measurement_is_not_accepted(){
        assert!(parse_summary(&EXAMPLE.replace("I: -12.3 LUFS","I: -12.3 LUFS\n I: -10 LUFS")).is_err());
    }
}
