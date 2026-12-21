//! Local audio -> one 48kHz f32le stereo pipe.
//! FFmpeg supplies the band-limited resampler; no new Cargo dependency.
//! Call pump outside the audio callback. No threads, device access or files
//! written. The caller owns the decoder in the existing session scope.
use super::{pcm_stream::{self, Decoder, MAX_FEED}, stream::{Stream,Ticket}};
use std::{fs::File, io::{self,Read,Seek,SeekFrom}, path::Path,
          process::{Child,ChildStdout,Command,Stdio}, os::{fd::{AsFd,AsRawFd,BorrowedFd},unix::fs::OpenOptionsExt}};

#[derive(Debug)]
pub enum Error {
    Io(io::Error), Format, Pcm(pcm_stream::Error), DecoderExit, ChangedSource,
}
impl From<io::Error> for Error {
    fn from(e:io::Error)->Self {Self::Io(e)}
}
impl From<pcm_stream::Error> for Error {
    fn from(e:pcm_stream::Error)->Self {Self::Pcm(e)}
}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct Format {pub channels:u16,pub rate:u32,pub bits:u16,pub frames:u64}
fn u16le(b:&[u8])->u16 {u16::from_le_bytes(b.try_into().unwrap())}
fn u32le(b:&[u8])->u32 {u32::from_le_bytes(b.try_into().unwrap())}

/// Inspect the same open regular file subsequently passed to FFmpeg.
/// Strict RIFF only; reject RF64, compressed/extensible/multichannel WAV.
/// Scan chunk headers without allocating or reading the whole track.
pub fn inspect(file:&mut File)->Result<Format,Error> {
    let meta=file.metadata()?;
    if !meta.is_file(){return Err(Error::Format);}
    file.seek(SeekFrom::Start(0))?;
    let mut head=[0;12];file.read_exact(&mut head)?;
    let end=u64::from(u32le(&head[4..8]))+8;
    if &head[..4]!=b"RIFF" || &head[8..]!=b"WAVE" ||
        end!=meta.len() || end<12 {return Err(Error::Format);}
    let mut pos=12;
    let mut fmt=None;
    let mut data=None;
    let mut chunks=0;
    while pos<end {
        chunks+=1;
        if chunks>4096 || end-pos<8 {return Err(Error::Format);}
        file.seek(SeekFrom::Start(pos))?;
        let mut h=[0;8];file.read_exact(&mut h)?;
        let len=u64::from(u32le(&h[4..]));
        let next=pos+8+len+(len&1);
        if next>end {return Err(Error::Format);}
        match &h[..4] {
            b"fmt "=>{
                if fmt.is_some() || !(16..=40).contains(&len) {return Err(Error::Format);}
                let mut b=[0;16];file.read_exact(&mut b)?;
                let (tag,ch,rate,byte_rate,align,bits)=(u16le(&b[0..2]),
                    u16le(&b[2..4]),u32le(&b[4..8]),u32le(&b[8..12]),
                    u16le(&b[12..14]),u16le(&b[14..16]));
                if !(ch==1 || ch==2) || !(8_000..=192_000).contains(&rate)
                    || !((tag==1 && [16,24,32].contains(&bits)) || (tag==3 && bits==32))
                    || align!=ch*(bits/8) || byte_rate!=rate*u32::from(align) {
                    return Err(Error::Format);
                }
                fmt=Some((ch,rate,bits,align));
            },
            b"data"=>{
                if data.is_some() || fmt.is_none() || len==0 {return Err(Error::Format);}
                data=Some(len);
            },
            _=>{},
        }
        pos=next;
    }
    let (channels,rate,bits,align)=fmt.ok_or(Error::Format)?;
    let bytes=data.ok_or(Error::Format)?;
    if bytes%u64::from(align)!=0{return Err(Error::Format);}
    file.seek(SeekFrom::Start(0))?;
    Ok(Format{channels,rate,bits,frames:bytes/u64::from(align)})
}

/// Explicit mono duplication (not FFmpeg's default rematrix attenuation).
/// No shell; pipe input is the already inspected open file.
pub fn args(channels:u16)->Result<Vec<&'static str>,Error>{
    let filter=match channels {
        1=>"pan=stereo|FL=c0|FR=c0,aresample=48000:filter_size=64:phase_shift=10:cutoff=0.95",
        2=>"aresample=48000:filter_size=64:phase_shift=10:cutoff=0.95",
        _=>return Err(Error::Format),
    };
    Ok(vec!["-nostdin","-hide_banner","-loglevel","error","-xerror",
            "-threads","1","-filter_threads","1","-protocol_whitelist","pipe",
            "-f","wav","-i","pipe:0","-map","0:a:0","-vn","-sn","-dn",
            "-af",filter,"-ac","2","-ar","48000","-c:a","pcm_f32le",
            "-f","f32le","pipe:1"])
}

// Only self-contained local formats. fd: retains seeking for MP4/M4A
// indexes at EOF. Never pass a filename/URL or allow nested file, network,
// playlist or concat input. Use identical filters for measurement and play.
pub fn audio_args(path:&Path,file:&mut File)->Result<(Option<Format>,Vec<&'static str>),Error>{
    if !crate::supported_audio_path(path){return Err(Error::Format);}
    if matches!(path.extension().and_then(|s|s.to_str()),Some(ext) if
        ext.eq_ignore_ascii_case("wav") || ext.eq_ignore_ascii_case("wave")){
        let fmt=inspect(file)?;
        return Ok((Some(fmt),args(fmt.channels)?));
    }
    const DEMUXERS:&str=concat!(
        "w64,flac,mp3,aac,mov,ogg,matroska,asf,aiff,caf,au,ac3,eac3,dts,dtshd,",
        "truehd,mlp,ape,tak,tta,wv,mpc,mpc8,shn,amr,amrnb,amrwb,dsf,iff,oma,rm,",
        "voc,qcp,ircam,sox,nistsphere,qoa,vqf,loas");
    Ok((None,vec!["-nostdin","-hide_banner","-loglevel","error","-xerror",
        "-threads","1","-filter_threads","1","-protocol_whitelist","fd",
        "-format_whitelist",DEMUXERS,"-i","fd:","-map","0:a:0","-vn","-sn","-dn",
        "-af","aresample=48000:filter_size=64:phase_shift=10:cutoff=0.95:ochl=stereo:clev=1",
        "-ac","2","-ar","48000","-c:a","pcm_f32le","-f","f32le","pipe:1"]))
}

// Linux fcntl constants (Arch x86_64). Only our owned stdout pipe is changed.
unsafe extern "C" {fn fcntl(fd:i32,cmd:i32,...)->i32;}
fn nonblocking(pipe:&ChildStdout)->io::Result<()> {
    let fd=pipe.as_raw_fd();
    let flags=unsafe{fcntl(fd,3)};
    if flags<0 || unsafe{fcntl(fd,4,flags|0o4000)}<0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub enum Pump { Backpressure, Pending, Frames(usize), Finished }

pub struct WavDecoder {
    child:Child,
    pipe:ChildStdout,
    decoder:Decoder,
    eof:bool,
    done:bool,
    pub format:Option<Format>,
}

/// File identity for a session-bound loudness measurement. Detects
/// ordinary replacement or edits, not an adversarial concurrent writer.
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct FileStamp {
    dev:u64, ino:u64, len:u64, mtime:i64, mtime_ns:i64, ctime:i64, ctime_ns:i64,
}
impl FileStamp {
    /// Stable local cache identity; not a cryptographic content proof.
    pub fn cache_key(&self)->String {
        format!("{}-{}-{}-{}-{}-{}-{}",self.dev,self.ino,self.len,self.mtime,self.mtime_ns,self.ctime,self.ctime_ns)
    }
    pub fn of(file:&File)->io::Result<Self>{
        use std::os::unix::fs::MetadataExt;
        let m=file.metadata()?;
        Ok(Self{dev:m.dev(),ino:m.ino(),len:m.len(),mtime:m.mtime(),
            mtime_ns:m.mtime_nsec(),ctime:m.ctime(),ctime_ns:m.ctime_nsec()})
    }
}
pub fn open_regular(path:&Path)->Result<File,Error>{
    if !std::fs::symlink_metadata(path)?.is_file(){return Err(Error::Format);}
    let file=std::fs::OpenOptions::new().read(true)
        .custom_flags(0o400000 | 0o4000).open(path)?;
    if !file.metadata()?.is_file(){return Err(Error::Format);}
    Ok(file)
}

impl WavDecoder {
    /// Do not poll a closed pipe while awaiting successful child exit.
    pub fn readable_pipe(&self)->Option<BorrowedFd<'_>> {
        (!self.eof).then(||self.pipe.as_fd())
    }
    pub fn open(path:&Path,ticket:Ticket)->Result<Self,Error> {
        Self::open_checked(path,ticket,None)
    }
    pub fn open_checked(path:&Path,ticket:Ticket,stamp:Option<FileStamp>)->Result<Self,Error> {
        let mut file=open_regular(path)?;
        let (format,decoder_args)=audio_args(path,&mut file)?;
        if let Some(expected)=stamp {
            if FileStamp::of(&file)?!=expected {return Err(Error::ChangedSource);}
        }
        let mut child=Command::new("ffmpeg").args(decoder_args)
            .stdin(Stdio::from(file)).stdout(Stdio::piped())
            .stderr(Stdio::null()).spawn()?;
        let pipe=child.stdout.take().expect("piped stdout");
        if let Err(e)=nonblocking(&pipe) {
            let _=child.kill();let _=child.wait();return Err(e.into());
        }
        Ok(Self{child,pipe,decoder:Decoder::new(ticket),eof:false,done:false,format})
    }
    /// At most one nonblocking read, bounded by the actual free queue.
    /// EOF is accepted only after successful process exit AND full frames.
    /// On any error caller must drop this decoder and stop its cue.
    pub fn pump(&mut self,stream:&mut Stream)->Result<Pump,Error> {
        if self.done{return Ok(Pump::Finished);}
        if self.eof {
            return match self.child.try_wait()? {
                None=>Ok(Pump::Pending),
                Some(status) if status.success()=>{
                    self.decoder.finish(stream)?;
                    self.done=true;Ok(Pump::Finished)
                },
                Some(_)=>Err(Error::DecoderExit),
            };
        }
        let budget=self.decoder.read_budget(stream)?;
        if budget==0{return Ok(Pump::Backpressure);}
        let mut bytes=[0;MAX_FEED];
        match self.pipe.read(&mut bytes[..budget]) {
            Ok(0)=>{self.eof=true;Ok(Pump::Pending)},
            Ok(n)=>Ok(Pump::Frames(self.decoder.feed(stream,&bytes[..n])?)),
            Err(e) if matches!(e.kind(),io::ErrorKind::WouldBlock|io::ErrorKind::Interrupted)
                =>Ok(Pump::Pending),
            Err(e)=>Err(e.into()),
        }
    }
}
impl Drop for WavDecoder {
    fn drop(&mut self) {
        if !matches!(self.child.try_wait(),Ok(Some(_))) {
            let _=self.child.kill();
            let _=self.child.wait();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mixer::{engine::{Gains,Output,TrackGain},stream::MAX_BLOCK};
    use std::{io::Write, path::PathBuf,time::{Duration,Instant}};
    struct Temp(PathBuf);
    impl Drop for Temp {fn drop(&mut self){let _=std::fs::remove_file(&self.0);}}
    fn wav(ch:u16,rate:u32,n:u32)->Temp {
        use std::sync::atomic::{AtomicU64,Ordering};
        static N:AtomicU64=AtomicU64::new(0);
        let p=Temp(std::env::temp_dir().join(format!("cuewire-m82-{}-{}.wav",
                    std::process::id(),N.fetch_add(1,Ordering::Relaxed))));
        let mut f=std::fs::OpenOptions::new().write(true).create_new(true).open(&p.0).unwrap();
        let size=n*u32::from(ch)*2;
        f.write_all(b"RIFF").unwrap();f.write_all(&(36+size).to_le_bytes()).unwrap();
        f.write_all(b"WAVEfmt ").unwrap();f.write_all(&16u32.to_le_bytes()).unwrap();
        f.write_all(&1u16.to_le_bytes()).unwrap();f.write_all(&ch.to_le_bytes()).unwrap();
        f.write_all(&rate.to_le_bytes()).unwrap();
        f.write_all(&(rate*u32::from(ch)*2).to_le_bytes()).unwrap();
        f.write_all(&(ch*2).to_le_bytes()).unwrap();f.write_all(&16u16.to_le_bytes()).unwrap();
        f.write_all(b"data").unwrap();f.write_all(&size.to_le_bytes()).unwrap();
        for _ in 0..n {
            f.write_all(&8192i16.to_le_bytes()).unwrap();
            if ch==2{f.write_all(&(-4096i16).to_le_bytes()).unwrap();}
        }
        p
    }
    #[test]
    fn header_and_malformed_length() {
        let p=wav(2,44100,4410);
        let mut f=File::open(&p.0).unwrap();
        assert_eq!(inspect(&mut f).unwrap(),Format{channels:2,rate:44100,bits:16,frames:4410});
        assert_eq!(f.stream_position().unwrap(),0);
        let f=std::fs::OpenOptions::new().write(true).open(&p.0).unwrap();
        f.set_len(44).unwrap();
        assert!(inspect(&mut File::open(&p.0).unwrap()).is_err());
    }
    #[test]
    fn explicit_layout_and_protocol() {
        assert!(args(1).unwrap().iter().any(|x|x.contains("FL=c0|FR=c0")));
        assert!(!args(2).unwrap().iter().any(|x|x.contains("pan=")));
        assert!(args(6).is_err());
        assert!(args(2).unwrap().contains(&"pipe:0"));
    }
    /// Explicit integration gate: cargo test ... -- --ignored
    /// Synthetic files only; no physical audio, no playback.
    #[test]
    #[ignore = "requires local ffmpeg"]
    fn actual_ffmpeg_mono_stereo_and_resampling() {
        for (ch,rate) in [(1,44100),(2,44100),(2,48000),(1,96000)] {
            let p=wav(ch,rate,rate/10);
            let mut s=Stream::new(Gains::default());
            let t=s.start(4,TrackGain::UNITY).unwrap();
            let mut d=WavDecoder::open(&p.0,t).unwrap();
            let deadline=Instant::now()+Duration::from_secs(5);
            let mut count=0;
            let mut rendered=Vec::new();
            loop {
                assert!(Instant::now()<deadline,"decoder stalled");
                match d.pump(&mut s).unwrap() {
                    Pump::Frames(n)=>count+=n,
                    Pump::Finished=>break,
                    Pump::Backpressure=>{
                        let mut out=[Output::default();MAX_BLOCK];
                        s.render(&[0.;MAX_BLOCK],&mut out).unwrap();
                        rendered.extend(out);
                    },
                    Pump::Pending=>std::thread::sleep(Duration::from_millis(1)),
                }
            }
            assert_eq!(count,4800);
            while s.status().queued>0 {
                let n=s.status().queued.min(MAX_BLOCK);
                let mut out=[Output::default();MAX_BLOCK];
                s.render(&[0.;MAX_BLOCK][..n],&mut out[..n]).unwrap();
                rendered.extend_from_slice(&out[..n]);
            }
            assert_eq!(rendered.len(),4800);
            assert_eq!(s.status().underruns,0);
            for x in &rendered[480..4320] {
                // Tolerance is for the external resampling filter, not
                // a relaxation of exact PCM framing or queue accounting.
                assert!((x.local_left-0.1125).abs()<0.00001);
                let right=if ch==1 {0.1125} else {-0.05625};
                assert!((x.local_right-right).abs()<0.00001);
            }
        }
    }
}
