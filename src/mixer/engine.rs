//! M8.1: deterministic streaming mixer contract, independent of transport.
//! 48 kHz, aligned mono voice and stereo music frames. No I/O or allocation
//! in processing. Voice input must already be processed by a separate DSP;
//! this module does NOT implement M6 or a PipeWire runtime.
//! No true-peak claim: the safety ceiling applies to discrete PCM samples.
pub const RATE: u32 = 48_000;
pub const RAMP_FRAMES: u32 = 240; // 5ms
pub const RELEASE_FRAMES: u32 = 4_800; // 100ms for full-scale gain recovery
pub const CEILING: f64 = 0.875; // exactly representable binary fraction

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    InvalidGain,
    InvalidTrackGain,
    LengthMismatch,
    InvalidSample(usize),
}

/// 0..10000 basis points (0..100% linear amplitude), not system volume.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Gain(u16);
impl Gain {
    pub fn new(value: u16) -> Result<Self, Error> {
        if value <= 10_000 { Ok(Self(value)) } else { Err(Error::InvalidGain) }
    }
    pub const ZERO: Self = Self(0);
    pub const UNITY: Self = Self(10_000);
    pub const fn basis_points(self) -> u16 { self.0 }
    fn linear(self) -> f64 { f64::from(self.0) / 10_000.0 }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Gains {
    pub voice: Gain,
    pub music_local: Gain,
    pub music_send: Gain,
    pub master_send: Gain,
}
impl Default for Gains {
    fn default() -> Self {
        // Explicit conservative startup defaults, not derived from OS volume.
        Self {
            voice: Gain::UNITY,
            music_local: Gain(4500),
            music_send: Gain(3500),
            master_send: Gain(8000),
        }
    }
}
impl Gains {
    fn values(self) -> [f64; 4] {
        [self.voice.linear(), self.music_local.linear(),
         self.music_send.linear(), self.master_send.linear()]
    }
}

/// Constant amplitude normalization for a single cue, prevalidated externally.
/// At most +6.02 dB of boost. Unity does not claim LUFS analysis.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct TrackGain(f64,f64); // send, local
impl TrackGain {
    pub const UNITY: Self = Self(1.0,1.0);
    pub fn new(value: f64) -> Result<Self, Error> {
        if value.is_finite() && (0.0..=2.0).contains(&value) {
            Ok(Self(value,value))
        } else { Err(Error::InvalidTrackGain) }
    }
    pub fn value(self) -> f64 { self.0 }
    pub fn local_value(self) -> f64 { self.1 }
    pub fn with_local(self, local: Self) -> Self { Self(self.0,local.1) }
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Input {
    pub voice: f32,
    pub music_left: f32,
    pub music_right: f32,
}

/// Explicit measurement points, not reconstructed from the combined output.
/// Contributions are post-user-gain/master, before shared send limiting.
/// master_pre == voice_send_pre + music_send_pre in f64 arithmetic.
/// Only the final bounded PCM is converted to f32.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Output {
    pub voice_send_pre: f64,
    pub music_send_pre: f64,
    pub master_pre: f64,
    pub send_attenuation: f64,
    pub local_attenuation: f64,
    pub virtual_mic: f32,
    pub local_left: f32,
    pub local_right: f32,
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Ramp {
    current: f64,
    target: f64,
    remaining: u32,
}
impl Ramp {
    fn new(value: f64) -> Self {
        Self { current: value, target: value, remaining: 0 }
    }
    fn set(&mut self, target: f64) {
        // Repeated identical commands must not restart an active ramp.
        if self.target != target {
            self.target = target;
            self.remaining = RAMP_FRAMES;
        }
    }
    fn next(&mut self) -> f64 {
        if self.remaining > 0 {
            self.current += (self.target - self.current) / f64::from(self.remaining);
            self.remaining -= 1;
            if self.remaining == 0 { self.current = self.target; }
        }
        self.current
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Safety {
    attenuation: f64,
}
impl Safety {
    fn new() -> Self { Self { attenuation: 1.0 } }
    fn step(&mut self, peak: f64) -> f64 {
        // Instantaneous attack, deterministic bounded release, common
        // multiplier for both local stereo channels.
        let required = if peak > CEILING { CEILING / peak } else { 1.0 };
        self.attenuation = (self.attenuation + 1.0/f64::from(RELEASE_FRAMES))
            .min(required);
        self.attenuation
    }
}

fn bounded_pcm(value: f64) -> f32 {
    // Guard against a floating-point rounding overshoot of the ceiling.
    value.clamp(-CEILING, CEILING) as f32
}

#[derive(Clone, Debug, PartialEq)]
pub struct Engine {
    requested: Gains,
    ramps: [Ramp; 4],
    send_safety: Safety,
    local_safety: Safety,
}
impl Engine {
    pub fn new(gains: Gains) -> Self {
        Self {
            requested: gains,
            ramps: gains.values().map(Ramp::new),
            send_safety: Safety::new(),
            local_safety: Safety::new(),
        }
    }
    pub fn requested(&self) -> Gains { self.requested }
    /// Effective amplitudes, ordered voice/local/send/master.
    pub fn effective(&self) -> [f64; 4] {
        self.ramps.map(|r| r.current)
    }
    pub fn set_gains(&mut self, gains: Gains) {
        self.requested = gains;
        for (ramp, target) in self.ramps.iter_mut().zip(gains.values()) {
            ramp.set(target);
        }
    }
    /// Block length does not change numerical results. Invalid input is
    /// rejected before either output or engine state is touched.
    /// TrackGain is constant for the block; caller owns cue boundaries.
    pub fn process(&mut self, input: &[Input], track_gain: TrackGain,
                   output: &mut [Output]) -> Result<(), Error> {
        if input.len() != output.len() { return Err(Error::LengthMismatch); }
        for (i, x) in input.iter().enumerate() {
            if ![x.voice,x.music_left,x.music_right].iter().all(|v| v.is_finite()) {
                return Err(Error::InvalidSample(i));
            }
        }
        for (x, y) in input.iter().zip(output.iter_mut()) {
            let [voice, local, send, master] = self.ramps.each_mut().map(Ramp::next);
            let left = f64::from(x.music_left) * track_gain.0;
            let right = f64::from(x.music_right) * track_gain.0;
            let v = f64::from(x.voice) * voice * master;
            let m = ((left + right) * 0.5) * send * master;
            let mixed = v + m;
            let la = f64::from(x.music_left) * track_gain.1 * local;
            let lb = f64::from(x.music_right) * track_gain.1 * local;
            let sg = self.send_safety.step(mixed.abs());
            let lg = self.local_safety.step(la.abs().max(lb.abs()));
            *y = Output {
                voice_send_pre: v, music_send_pre: m, master_pre: mixed,
                send_attenuation: sg, local_attenuation: lg,
                virtual_mic: bounded_pcm(mixed * sg),
                local_left: bounded_pcm(la * lg),
                local_right: bounded_pcm(lb * lg),
            };
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn unity() -> Gains {
        Gains { voice:Gain::UNITY,music_local:Gain::UNITY,
                music_send:Gain::UNITY,master_send:Gain::UNITY }
    }
    fn one(gains:Gains, input:Input, track:TrackGain) -> Output {
        let mut out=[Output::default()];
        Engine::new(gains).process(&[input],track,&mut out).unwrap();
        out[0]
    }
    fn sig(voice:f32,l:f32,r:f32)->Input {
        Input{voice,music_left:l,music_right:r}
    }
    #[test]
    fn independent_paths_and_exact_mono_fold() {
        let x=sig(0.25,0.5,-0.25);
        let a=one(unity(),x,TrackGain::UNITY);
        assert_eq!((a.voice_send_pre,a.music_send_pre,a.master_pre),
                   (0.25,0.125,0.375));
        assert_eq!((a.local_left,a.local_right),(0.5,-0.25));
        let b=one(Gains{music_local:Gain::ZERO,..unity()},x,TrackGain::UNITY);
        assert_eq!(b.virtual_mic,a.virtual_mic);
        assert_eq!((b.local_left,b.local_right),(0.,0.));
        let c=one(Gains{music_send:Gain::ZERO,..unity()},x,TrackGain::UNITY);
        assert_eq!(c.virtual_mic,0.25);
        assert_eq!((c.local_left,c.local_right),(a.local_left,a.local_right));
        let d=one(Gains{voice:Gain::ZERO,..unity()},x,TrackGain::UNITY);
        assert_eq!(d.virtual_mic,0.125);
        let e=one(Gains{master_send:Gain::ZERO,..unity()},x,TrackGain::UNITY);
        assert_eq!(e.virtual_mic,0.);
        assert_eq!((e.local_left,e.local_right),(a.local_left,a.local_right));
    }
    #[test]
    fn local_track_gain_does_not_change_send(){
        let x=sig(0.125,0.125,0.25);
        let a=one(unity(),x,TrackGain::UNITY);
        let b=one(unity(),x,TrackGain::UNITY.with_local(TrackGain::new(2.).unwrap()));
        assert_eq!(a.virtual_mic,b.virtual_mic);
        assert_eq!(a.voice_send_pre,b.voice_send_pre);
        assert_eq!(a.music_send_pre,b.music_send_pre);
        assert_eq!(b.local_left,2.*a.local_left);
        assert_eq!(b.local_right,2.*a.local_right);
    }
    #[test]
    fn normalized_music_is_shared_but_does_not_change_voice() {
        let a=one(unity(),sig(0.125,0.125,0.25),TrackGain::UNITY);
        let b=one(unity(),sig(0.125,0.125,0.25),TrackGain::new(2.).unwrap());
        assert_eq!(a.voice_send_pre,b.voice_send_pre);
        assert_eq!(b.music_send_pre,2.*a.music_send_pre);
        assert_eq!(b.local_left,2.*a.local_left);
        assert_eq!(b.local_right,2.*a.local_right);
    }
    #[test]
    fn cancellation_does_not_invent_energy() {
        let a=one(unity(),sig(-0.5,0.5,0.5),TrackGain::UNITY);
        assert_eq!(a.virtual_mic,0.);
        assert_eq!(a.send_attenuation,1.);
        let b=one(unity(),sig(0.,0.5,-0.5),TrackGain::UNITY);
        assert_eq!(b.virtual_mic,0.);
        assert_eq!((b.local_left,b.local_right),(0.5,-0.5));
    }
    #[test]
    fn sample_ceiling_and_stereo_linked_safety() {
        let a=one(unity(),sig(1.,1.,0.5),TrackGain::UNITY);
        assert_eq!(a.virtual_mic,CEILING as f32);
        assert_eq!(a.local_left,CEILING as f32);
        assert_eq!(a.local_right,(CEILING/2.) as f32);
        assert!(a.send_attenuation<1. && a.local_attenuation<1.);
        let b=one(unity(),sig(-f32::MAX,-f32::MAX,f32::MAX),TrackGain::new(2.).unwrap());
        assert!(b.virtual_mic.abs()<=CEILING as f32);
        assert!(b.local_left.abs()<=CEILING as f32);
        assert!(b.local_right.abs()<=CEILING as f32);
    }
    #[test]
    fn release_is_bounded_and_send_local_safety_independent() {
        let mut e=Engine::new(unity());
        let input=[sig(1.,0.5,0.5),sig(0.,0.1,0.1),sig(0.,0.,0.)];
        let mut out=[Output::default();3];
        e.process(&input,TrackGain::UNITY,&mut out).unwrap();
        assert!(out[0].send_attenuation<1.);
        assert_eq!(out[0].local_attenuation,1.);
        assert!(out[1].send_attenuation>out[0].send_attenuation);
        assert_eq!(out[1].send_attenuation,
                   out[0].send_attenuation+1./f64::from(RELEASE_FRAMES));
        assert_eq!(out[2].virtual_mic,0.);
        assert_eq!(out[2].local_left,0.);
    }
    #[test]
    fn music_stop_leaves_voice_path_live_and_local_silent() {
        let mut e=Engine::new(unity());
        let input=[sig(0.125,0.25,0.25),sig(0.125,0.,0.)];
        let mut out=[Output::default();2];
        e.process(&input,TrackGain::UNITY,&mut out).unwrap();
        assert_eq!(out[0].virtual_mic,0.375);
        assert_eq!(out[1].virtual_mic,0.125);
        assert_eq!(out[0].voice_send_pre,out[1].voice_send_pre);
        assert_eq!(out[1].music_send_pre,0.);
        assert_eq!((out[1].local_left,out[1].local_right),(0.,0.));
    }
    #[test]
    fn ramp_reaches_target_at_exact_sample_and_duplicate_is_idempotent() {
        let mut e=Engine::new(unity());
        let gains=Gains{voice:Gain::ZERO,..unity()};
        e.set_gains(gains);
        let input=vec![sig(0.25,0.,0.);RAMP_FRAMES as usize];
        let mut out=vec![Output::default();input.len()];
        e.process(&input[..100],TrackGain::UNITY,&mut out[..100]).unwrap();
        e.set_gains(gains);
        e.process(&input[100..],TrackGain::UNITY,&mut out[100..]).unwrap();
        assert_eq!(e.effective()[0],0.);
        assert_eq!(out.last().unwrap().virtual_mic,0.);
        assert!(out[0].virtual_mic>0.24 && out[0].virtual_mic<0.25);
        assert!(out.windows(2).all(|w|w[0].virtual_mic>=w[1].virtual_mic));
    }
    #[test]
    fn exact_partition_invariance_including_ramp_and_limiter() {
        let input:Vec<_>=(0..11_003).map(|n| {
            let a=((n*17%257) as f32-128.)/64.;
            sig(a,a/2.,-a/4.)
        }).collect();
        let mut a=Engine::new(unity());
        a.set_gains(Gains::default());
        let mut b=a.clone();
        let mut x=vec![Output::default();input.len()];
        let mut y=x.clone();
        a.process(&input,TrackGain::UNITY,&mut x).unwrap();
        for (i,o) in input.chunks(137).zip(y.chunks_mut(137)) {
            b.process(i,TrackGain::UNITY,o).unwrap();
        }
        assert_eq!(x,y);
        assert_eq!(a,b);
    }
    #[test]
    fn invalid_input_is_transactional() {
        let mut e=Engine::new(unity());
        e.set_gains(Gains::default());
        let before=e.clone();
        let marker=Output{virtual_mic:0.123,..Output::default()};
        let mut out=[marker;2];
        assert_eq!(e.process(&[sig(0.,0.,0.),sig(0.,f32::NAN,0.)],
                             TrackGain::UNITY,&mut out),Err(Error::InvalidSample(1)));
        assert_eq!(e,before);
        assert_eq!(out,[marker;2]);
        assert_eq!(e.process(&[],TrackGain::UNITY,&mut out),Err(Error::LengthMismatch));
        assert_eq!(e,before);
        assert_eq!(out,[marker;2]);
    }
    #[test]
    fn bounded_gain_types_refuse_bad_parameters() {
        assert!(Gain::new(10_001).is_err());
        assert_eq!(Gain::new(5000).unwrap().linear(),0.5);
        for x in [-1.,2.01,f64::NAN,f64::INFINITY] {
            assert!(TrackGain::new(x).is_err());
        }
    }
}
