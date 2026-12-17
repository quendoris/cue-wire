//! Explicit pre-session and requested live track loudness/true-peak analysis.
//! No changes to original audio, no persistent cache, no automatic scan.
use cuewire::{Config,mixer::{normalization::{self,Measurement,Plan},
    wav_stream::{self,FileStamp}}};
use std::{collections::BTreeMap,io::{Seek,SeekFrom},process::{Command,Stdio},
    path::Path};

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
fn analyze(path:&Path)->Result<Track,String>{analyze_with_priority(path,false)}
pub(crate) fn analyze_live(path:&Path)->Result<Track,String>{analyze_with_priority(path,true)}
fn analyze_with_priority(path:&Path,low_priority:bool)->Result<Track,String>{
    let mut file=wav_stream::open_regular(path).map_err(err)?;
    let stamp=FileStamp::of(&file).map_err(err)?;
    let fmt=wav_stream::inspect(&mut file).map_err(err)?;
    if fmt.frames*1000 < u64::from(fmt.rate)*400 {
        return Err("track shorter than the 400ms loudness gate".into());
    }
    let hash=timed("sha256sum","60s",low_priority).stdin(Stdio::from(file.try_clone().map_err(err)?))
        .output().map_err(err)?;
    if !hash.status.success(){return Err("SHA-256 failed or timed out".into());}
    let hash=String::from_utf8(hash.stdout).map_err(err)?;
    let sha256=hash.split_whitespace().next().ok_or("missing SHA-256")?.to_string();
    if sha256.len()!=64 || !sha256.bytes().all(|b|b.is_ascii_hexdigit()){
        return Err("invalid SHA-256".into());
    }
    file.seek(SeekFrom::Start(0)).map_err(err)?;
    let args=wav_stream::args(fmt.channels).map_err(err)?;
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
    // Add 0.1 dB to reported peak as a conservative decimal-reporting
    // margin. This is not a proof of true-peak estimator accuracy.
    let plan=normalization::plan(Measurement{
        true_peak_dbtp:measured.true_peak_dbtp+0.1,..measured
    }).map_err(err)?;
    let local_plan=normalization::plan_local(Measurement{
        true_peak_dbtp:measured.true_peak_dbtp+0.1,..measured
    }).map_err(err)?;
    Ok(Track{stamp,sha256,measured,plan,local_plan})
}
pub fn prepare(config:&Config)->Result<Library,String>{
    let mut library=Library::new();
    for (id,path) in &config.cues{
        if crate::INTERRUPTED.load(std::sync::atomic::Ordering::SeqCst){
            return Err("analysis interrupted".into());
        }
        let t=analyze(path).map_err(|e|format!("cue {id}: {e}"))?;
        eprintln!("[cuewire] cue {id}: I={:.1} LUFS TP={:.1} dBTP gain={:+.1} dB SHA256={}",
            t.measured.integrated_lufs,t.measured.true_peak_dbtp,t.plan.applied_db,t.sha256);
        eprintln!("[cuewire] cue {id}: local gain={:+.1} dB; predicted={:.1} LUFS target=-8.3 LUFS peak_limited={} boost_limited={}; send stereo proxy={:.1} LUFS peak_limited={} boost_limited={}",
            t.local_plan.applied_db,t.measured.integrated_lufs+t.local_plan.applied_db,
            t.local_plan.peak_limited,t.local_plan.boost_limited,
            t.measured.integrated_lufs+t.plan.applied_db,t.plan.peak_limited,t.plan.boost_limited);
        library.insert(*id,t);
    }
    Ok(library)
}
#[cfg(test)]
mod tests{
    use super::*;
    const EXAMPLE:&str="Summary:\n Integrated loudness:\n I: -70.0 LUFS\n True peak:\n Peak: -inf dBFS\n\
Summary:\n Integrated loudness:\n I: -12.3 LUFS\n Threshold: -22.3 LUFS\n Loudness range:\n LRA: 4.0 LU\n True peak:\n Peak: -0.2 dBFS\n";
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
    fn duplicate_measurement_is_not_accepted(){
        assert!(parse_summary(&EXAMPLE.replace("I: -12.3 LUFS","I: -12.3 LUFS\n I: -10 LUFS")).is_err());
    }
}
