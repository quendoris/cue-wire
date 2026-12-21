//! M8.2a: bounded, transport-independent stereo cue scheduler.
//! One producer of decoded 48kHz frames; one microphone-clock consumer.
//! No I/O, threads, wall clock, resampler, or audio device changes.
use super::engine::{self, Engine, Gains, Input, Output, TrackGain};
use std::collections::VecDeque;

pub const MAX_BUFFER: usize = 4_800; // 100ms
// Decode ahead only in the live transport. The hotkey still starts playback
// at PREFILL, and cut() invalidates all unrendered music immediately.
pub const LIVE_BUFFER: usize = engine::RATE as usize; // 1s stereo, 375 KiB
pub const PREFILL: usize = 960; // 20ms
pub const FADE: usize = 240; // 5ms
pub const MAX_BLOCK: usize = 960;

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Stereo {
    pub left: f32,
    pub right: f32,
}
impl Stereo {
    fn valid(self) -> bool { self.left.is_finite() && self.right.is_finite() }
    fn scaled(self, gain: f32) -> Self {
        Self { left: self.left * gain, right: self.right * gain }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Ticket(u64);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    InvalidSlot, ExhaustedTickets, StaleTicket, AlreadyFinished,
    BufferFull, InvalidMusic(usize), InvalidVoice(usize), InvalidBlock,
    Mixer(engine::Error),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum State { Idle, Buffering, Playing, Draining, Fading }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Status {
    pub slot: Option<u16>,
    pub state: State,
    pub queued: usize,
    pub consumed: u64,
    pub clock: u64,
    pub underruns: u64,
}

#[derive(Clone, Copy)]
struct Cue {
    slot: u16,
    ticket: Ticket,
    gain: TrackGain,
    eof: bool,
    buffering: bool,
    fade_in: usize,
    consumed: u64,
}
#[derive(Clone, Copy)]
struct Tail {
    sample: Stereo,
    gain: TrackGain,
    remaining: usize,
}

pub struct Stream {
    engine: Engine,
    queue: VecDeque<Stereo>,
    limit: usize,
    cue: Option<Cue>,
    tail: Option<Tail>,
    last: Option<(Stereo, TrackGain)>,
    generation: u64,
    clock: u64,
    underruns: u64,
}

impl Stream {
    pub fn new(gains: Gains) -> Self {
        Self::with_limit(gains, MAX_BUFFER)
    }
    pub fn live(gains: Gains) -> Self {
        Self::with_limit(gains, LIVE_BUFFER)
    }
    fn with_limit(gains: Gains, limit: usize) -> Self {
        Self {
            engine: Engine::new(gains),
            queue: VecDeque::with_capacity(limit), limit,
            cue: None, tail: None, last: None, generation: 0,
            clock: 0, underruns: 0,
        }
    }
    pub fn set_gains(&mut self, gains: Gains) { self.engine.set_gains(gains); }
    pub fn requested(&self) -> Gains { self.engine.requested() }
    pub fn effective(&self) -> [f64; 4] { self.engine.effective() }
    pub fn status(&self) -> Status {
        let state = if self.tail.is_some() { State::Fading }
            else if let Some(c) = self.cue {
                if c.buffering { State::Buffering }
                else if c.eof { State::Draining }
                else { State::Playing }
            } else { State::Idle };
        Status {
            slot: self.cue.map(|c| c.slot), state, queued: self.queue.len(),
            consumed: self.cue.map_or(0, |c| c.consumed),
            clock: self.clock, underruns: self.underruns,
        }
    }
    /// Stop/replacement invalidates all old producer tickets. A bounded
    /// held-last-sample fade is a transition signal, not decoded source
    /// content. It does not touch the voice or reset mixer safety.
    fn cut(&mut self) {
        if self.tail.is_none() {
            if let Some((sample,gain)) = self.last.take() {
                self.tail=Some(Tail{sample,gain,remaining:FADE});
            }
        }
        self.last=None;
        self.cue=None;
        self.queue.clear();
    }
    pub fn stop(&mut self) { self.cut(); }
    pub fn start(&mut self, slot:u16, gain:TrackGain) -> Result<Ticket,Error> {
        if usize::from(slot)>=crate::MAX_TRACKS { return Err(Error::InvalidSlot); }
        let generation=self.generation.checked_add(1).ok_or(Error::ExhaustedTickets)?;
        self.cut();
        self.generation=generation;
        let ticket=Ticket(generation);
        self.cue=Some(Cue {
            slot,ticket,gain,eof:false,buffering:true,fade_in:0,consumed:0,
        });
        Ok(ticket)
    }
    fn producer(&self,ticket:Ticket)->Result<Cue,Error> {
        let c=self.cue.filter(|c|c.ticket==ticket).ok_or(Error::StaleTicket)?;
        if c.eof { return Err(Error::AlreadyFinished); }
        Ok(c)
    }
    pub fn writable(&self,ticket:Ticket)->Result<usize,Error> {
        self.producer(ticket)?;
        Ok(self.limit-self.queue.len())
    }
    /// All-or-nothing. A producer must retry a full buffer, never overwrite
    /// unread audio. No mutation on invalid samples or stale ticket.
    pub fn push(&mut self,ticket:Ticket,frames:&[Stereo])->Result<(),Error> {
        self.producer(ticket)?;
        if frames.len()>self.limit-self.queue.len() {return Err(Error::BufferFull);}
        if let Some(i)=frames.iter().position(|x|!x.valid()) {
            return Err(Error::InvalidMusic(i));
        }
        self.queue.extend(frames.iter().copied());
        Ok(())
    }
    /// Explicit decoder EOF; the transport must call only after a
    /// successful decoder exit and after all complete frames are queued.
    pub fn finish(&mut self,ticket:Ticket)->Result<(),Error> {
        self.producer(ticket)?;
        self.cue.as_mut().unwrap().eof=true;
        Ok(())
    }
    fn silence()->(Stereo,TrackGain) { (Stereo::default(),TrackGain::UNITY) }
    fn next_tail(&mut self)->Option<(Stereo,TrackGain)> {
        let mut t=self.tail?;
        t.remaining-=1;
        let value=t.sample.scaled(t.remaining as f32/FADE as f32);
        self.tail=if t.remaining==0 {None} else {Some(t)};
        Some((value,t.gain))
    }
    fn music(&mut self)->(Stereo,TrackGain) {
        if let Some(x)=self.next_tail() {return x;}
        let Some(mut c)=self.cue else {return Self::silence();};
        if c.buffering {
            if self.queue.len()<PREFILL && !c.eof {return Self::silence();}
            c.buffering=false;
            c.fade_in=0;
        }
        let Some(frame)=self.queue.pop_front() else {
            if c.eof {
                self.cue=None;
                // Late EOF can arrive just after the queue's final frame
                // was rendered. Fade that last sample rather than making
                // an abrupt cut. This is not an underrun.
                if let Some((sample,gain))=self.last.take() {
                    self.tail=Some(Tail{sample,gain,remaining:FADE});
                }
                return self.next_tail().unwrap_or_else(Self::silence);
            }
            // Starvation: count once, preserve the mic clock, fade the last
            // music sample to zero, then wait for a new prefill.
            self.underruns=self.underruns.saturating_add(1);
            c.buffering=true;
            self.cue=Some(c);
            if let Some((sample,gain))=self.last.take() {
                self.tail=Some(Tail{sample,gain,remaining:FADE});
            }
            return self.next_tail().unwrap_or_else(Self::silence);
        };
        c.consumed=c.consumed.saturating_add(1);
        c.fade_in=(c.fade_in+1).min(FADE);
        let attack=c.fade_in as f32/FADE as f32;
        // If EOF is known, the last source frame is exactly zero.
        // Late EOF cannot retroactively fade already rendered samples.
        let release=if c.eof {
            self.queue.len().min(FADE) as f32/FADE as f32
        } else {1.0};
        let sample=frame.scaled(attack.min(release));
        self.last=Some((sample,c.gain));
        if c.eof && self.queue.is_empty() {
            self.cue=None;
            self.last=None;
        } else {
            self.cue=Some(c);
        }
        (sample,c.gain)
    }
    /// One output per supplied voice frame, even while music buffers,
    /// underruns, stops or reaches EOF. Control/producer events occur
    /// between calls at explicit sample indices. Bounded work per call.
    pub fn render(&mut self,voice:&[f32],out:&mut [Output])->Result<(),Error> {
        if voice.len()!=out.len() || voice.len()>MAX_BLOCK {
            return Err(Error::InvalidBlock);
        }
        if let Some(i)=voice.iter().position(|v|!v.is_finite()) {
            return Err(Error::InvalidVoice(i));
        }
        for (&v,dst) in voice.iter().zip(out.iter_mut()) {
            let (m,gain)=self.music();
            let input=Input{voice:v,music_left:m.left,music_right:m.right};
            self.engine.process(std::slice::from_ref(&input),gain,
                                std::slice::from_mut(dst)).map_err(Error::Mixer)?;
            self.clock=self.clock.saturating_add(1);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::engine::Gain;
    fn stream()->Stream {
        Stream::new(Gains{voice:Gain::UNITY,music_local:Gain::UNITY,
                          music_send:Gain::UNITY,master_send:Gain::UNITY})
    }
    fn tone()->Stereo {Stereo{left:0.25,right:0.125}}
    fn render(s:&mut Stream,n:usize)->Vec<Output> {
        let mut out=vec![Output::default();n];
        s.render(&vec![0.125;n],&mut out).unwrap();
        out
    }
    #[test]
    fn prefill_and_one_clock_for_both_outputs() {
        let mut s=stream();
        let t=s.start(4,TrackGain::UNITY).unwrap();
        s.push(t,&vec![tone();PREFILL-1]).unwrap();
        assert!(render(&mut s,17).iter().all(|x|x.virtual_mic==0.125));
        assert_eq!(s.status().consumed,0);
        s.push(t,&[tone()]).unwrap();
        let x=render(&mut s,FADE);
        assert_eq!(x[FADE-1].local_left,0.25);
        assert_eq!(x[FADE-1].local_right,0.125);
        assert_eq!(x[FADE-1].music_send_pre,0.1875);
        assert_eq!(s.status().clock,(17+FADE) as u64);
        assert_eq!(s.status().consumed,FADE as u64);
    }
    #[test]
    fn bounded_queue_and_atomic_rejection() {
        let mut s=stream();
        let t=s.start(0,TrackGain::UNITY).unwrap();
        s.push(t,&vec![tone();MAX_BUFFER]).unwrap();
        assert_eq!(s.writable(t),Ok(0));
        assert_eq!(s.push(t,&[tone()]),Err(Error::BufferFull));
        assert_eq!(s.status().queued,MAX_BUFFER);
        render(&mut s,1);
        assert_eq!(s.push(t,&[Stereo{left:f32::NAN,right:0.}]),Err(Error::InvalidMusic(0)));
        assert_eq!(s.writable(t),Ok(1));
    }
    #[test]
    fn stop_fades_only_music_and_stale_producer_is_rejected() {
        let mut s=stream();
        let t=s.start(4,TrackGain::UNITY).unwrap();
        s.push(t,&vec![tone();PREFILL]).unwrap();
        render(&mut s,FADE);
        s.stop();
        assert_eq!(s.push(t,&[tone()]),Err(Error::StaleTicket));
        let x=render(&mut s,FADE);
        assert!(x.iter().all(|v|v.voice_send_pre==0.125));
        assert!(x.windows(2).all(|w|w[0].local_left>=w[1].local_left));
        assert_eq!(x.last().unwrap().local_left,0.);
        assert_eq!(s.status().state,State::Idle);
        assert_eq!(render(&mut s,1)[0].virtual_mic,0.125);
    }
    #[test]
    fn replacement_keeps_old_gain_during_tail_and_never_consumes_old_queue() {
        let mut s=stream();
        let t=s.start(4,TrackGain::new(2.).unwrap()).unwrap();
        s.push(t,&vec![tone();PREFILL]).unwrap();
        render(&mut s,FADE);
        let u=s.start(5,TrackGain::UNITY).unwrap();
        assert_eq!(s.finish(t),Err(Error::StaleTicket));
        s.push(u,&vec![Stereo{left:-0.25,right:-0.125};PREFILL]).unwrap();
        let tail=render(&mut s,FADE);
        assert!(tail[0].local_left>0.49);
        assert_eq!(tail[FADE-1].local_left,0.);
        assert_eq!(s.status().consumed,0);
        let next=render(&mut s,FADE);
        assert_eq!(next[FADE-1].local_left,-0.25);
    }
    #[test]
    fn underrun_counted_once_then_prefill_and_resume() {
        let mut s=stream();
        let t=s.start(1,TrackGain::UNITY).unwrap();
        s.push(t,&vec![tone();PREFILL]).unwrap();
        render(&mut s,PREFILL);
        let tail=render(&mut s,FADE);
        assert_eq!(tail[FADE-1].local_left,0.);
        assert_eq!(s.status().underruns,1);
        assert!(render(&mut s,MAX_BLOCK).iter().all(|x|x.virtual_mic==0.125));
        assert_eq!(s.status().underruns,1);
        s.push(t,&vec![tone();PREFILL]).unwrap();
        assert_eq!(render(&mut s,FADE)[FADE-1].local_left,0.25);
    }
    #[test]
    fn short_eof_plays_without_prefill_and_ends_at_zero() {
        let mut s=stream();
        let t=s.start(2,TrackGain::UNITY).unwrap();
        s.push(t,&vec![tone();100]).unwrap();
        s.finish(t).unwrap();
        assert_eq!(s.push(t,&[tone()]),Err(Error::AlreadyFinished));
        let x=render(&mut s,101);
        assert!(x[..99].iter().any(|x|x.local_left>0.));
        assert_eq!(x[99].local_left,0.);
        assert_eq!(x[100].virtual_mic,0.125);
        assert_eq!(s.status().state,State::Idle);
        assert_eq!(s.status().underruns,0);
    }
    #[test]
    fn late_eof_fades_without_counting_underrun() {
        let mut s=stream();
        let t=s.start(2,TrackGain::UNITY).unwrap();
        s.push(t,&vec![tone();PREFILL]).unwrap();
        assert_eq!(render(&mut s,PREFILL).last().unwrap().local_left,0.25);
        s.finish(t).unwrap();
        let tail=render(&mut s,FADE);
        assert!(tail[0].local_left>0.24);
        assert_eq!(tail[FADE-1].local_left,0.);
        assert!(tail.iter().all(|x|x.voice_send_pre==0.125));
        assert_eq!(s.status().state,State::Idle);
        assert_eq!(s.status().underruns,0);
    }
    #[test]
    fn empty_eof_is_not_underrun() {
        let mut s=stream();
        let t=s.start(0,TrackGain::UNITY).unwrap();
        s.finish(t).unwrap();
        assert_eq!(render(&mut s,1)[0].virtual_mic,0.125);
        assert_eq!(s.status().state,State::Idle);
        assert_eq!(s.status().underruns,0);
    }
    #[test]
    fn block_partition_is_exact_given_same_event_boundaries() {
        let mut a=stream();let mut b=stream();
        for s in [&mut a,&mut b] {
            let t=s.start(3,TrackGain::UNITY).unwrap();
            s.push(t,&vec![tone();PREFILL]).unwrap();
            s.finish(t).unwrap();
        }
        let x=render(&mut a,MAX_BLOCK);
        let mut y=Vec::new();
        for n in [1,137,240,582] {y.extend(render(&mut b,n));}
        assert_eq!(x,y);
        assert_eq!(a.status(),b.status());
    }
    #[test]
    fn invalid_voice_leaves_clock_queue_and_destination_unchanged() {
        let mut s=stream();
        let t=s.start(0,TrackGain::UNITY).unwrap();
        s.push(t,&vec![tone();PREFILL]).unwrap();
        let before=s.status();
        let marker=Output{virtual_mic:0.3,..Output::default()};
        let mut out=[marker;2];
        assert_eq!(s.render(&[0.,f32::NAN],&mut out),Err(Error::InvalidVoice(1)));
        assert_eq!(s.status(),before);
        assert_eq!(out,[marker;2]);
        assert_eq!(s.render(&[0.],&mut out),Err(Error::InvalidBlock));
        assert_eq!(s.status(),before);
    }
}

#[cfg(test)]
mod wide_track_id_tests {
    use super::*;
    #[test]
    fn wide_track_id_preserves_scheduler_identity(){
        let mut s=Stream::new(Gains::default());
        s.start(511,TrackGain::UNITY).unwrap();
        assert_eq!(s.status().slot,Some(511));
        assert!(matches!(s.start(512,TrackGain::UNITY),Err(Error::InvalidSlot)));
        assert_eq!(s.status().slot,Some(511));
    }
}
