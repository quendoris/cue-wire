//! Both outputs share the same frame index and mixer. Each can drain
//! independently over a short scheduling delay in the other pw-play.
use super::{err, transient, Scope, Stream, FRAMES};
use crate::ready::Interest;
use cuewire::mixer::engine::Output;
use std::{collections::VecDeque, io::{self, Read, Write}, os::fd::AsFd};

// Only use this space on backpressure. Never wait to fill it. Reserve room
// for a complete input block in *both* queues before advancing the clock.
pub(super) const OUT_FRAMES: usize = 5 * FRAMES; // 25 ms at 48 kHz
const BLOCKS_PER_TURN: usize = 8;

struct Sink<const STRIDE: usize> {
    bytes: VecDeque<u8>,
}
impl<const STRIDE: usize> Sink<STRIDE> {
    fn new() -> Self {
        Self { bytes: VecDeque::with_capacity(OUT_FRAMES * STRIDE) }
    }
    fn room(&self) -> bool {
        self.bytes.len() <= (OUT_FRAMES - FRAMES) * STRIDE
    }
    fn pending(&self) -> usize {
        self.bytes.len().div_ceil(STRIDE)
    }
    fn interest(pipe: &impl AsFd, pending: bool) -> Interest<'_> {
        if pending { Interest::Write(pipe.as_fd()) } else { Interest::Ignore }
    }
    fn flush(&mut self, pipe: &mut impl Write) -> io::Result<bool> {
        let before = self.bytes.len();
        // A wrapped deque has at most two contiguous regions. Retain any
        // unwritten suffix, including a write that ended midway through f32.
        for _ in 0..2 {
            if self.bytes.is_empty() { break; }
            let bytes = self.bytes.as_slices().0;
            let len = bytes.len();
            let n = match pipe.write(bytes) {
                Ok(0) => return Err(io::Error::new(io::ErrorKind::WriteZero, "PCM write zero")),
                Ok(n) => n,
                Err(e) if transient(&e) => break,
                Err(e) => return Err(e),
            };
            self.bytes.drain(..n);
            if n < len { break; }
        }
        Ok(self.bytes.len() != before)
    }
}

#[derive(Default)]
pub(super) struct Progress {
    pub input: bool,
    pub send: bool,
    pub local: bool,
    pub send_backlog: usize,
    pub local_backlog: usize,
}

pub(super) struct Transport {
    capture: [u8; FRAMES * 4],
    used: usize,
    send: Sink<4>,
    local: Sink<8>,
}

impl Transport {
    pub fn new() -> Self {
        Self { capture: [0; FRAMES * 4], used: 0, send: Sink::new(), local: Sink::new() }
    }
    pub fn pending(&self) -> bool {
        !self.send.bytes.is_empty() || !self.local.bytes.is_empty()
    }
    fn can_capture(&self) -> bool {
        (self.send.bytes.is_empty() || self.local.bytes.is_empty()) &&
            self.send.room() && self.local.room()
    }
    pub fn interests<'a>(&self, input: &'a impl AsFd, send: &'a impl AsFd,
                         local: &'a impl AsFd) -> [Interest<'a>; 3] {
        [
            if self.can_capture() { Interest::Read(input.as_fd()) } else { Interest::Ignore },
            Sink::<4>::interest(send, !self.send.bytes.is_empty()),
            Sink::<8>::interest(local, !self.local.bytes.is_empty()),
        ]
    }
    fn encode(&mut self, stream: &mut Stream, scope: &mut Scope) -> Result<(), String> {
        let n = self.used / 4;
        if n == 0 { return Ok(()); }
        debug_assert!(self.can_capture());
        let mut voice = [0.; FRAMES];
        let mut out = [Output::default(); FRAMES];
        for (i, x) in voice[..n].iter_mut().enumerate() {
            *x = f32::from_le_bytes(self.capture[i*4..i*4+4].try_into().unwrap());
        }
        stream.render(&voice[..n], &mut out[..n]).map_err(err)?;
        scope.push(&out[..n]);
        for x in &out[..n] {
            self.send.bytes.extend(x.virtual_mic.to_le_bytes());
            self.local.bytes.extend(x.local_left.to_le_bytes());
            self.local.bytes.extend(x.local_right.to_le_bytes());
        }
        self.capture.copy_within(n*4..self.used, 0);
        self.used -= n*4;
        Ok(())
    }
    pub fn pump(&mut self, input: &mut impl Read, send: &mut impl Write,
                local: &mut impl Write, stream: &mut Stream, scope: &mut Scope)
                -> Result<Progress, String> {
        let mut p = Progress::default();
        for turn in 0..=BLOCKS_PER_TURN {
            p.send |= self.send.flush(send).map_err(|e| format!("PCM send write: {e}"))?;
            p.local |= self.local.flush(local).map_err(|e| format!("PCM local write: {e}"))?;
            p.send_backlog = p.send_backlog.max(self.send.pending());
            p.local_backlog = p.local_backlog.max(self.local.pending());
            // Flush even the last block before yielding to the control loop.
            if turn == BLOCKS_PER_TURN || !self.can_capture() { break; }
            match input.read(&mut self.capture[self.used..]) {
                Ok(0) => return Err("PCM capture EOF".into()),
                Ok(n) => { self.used += n; p.input = true; }
                Err(e) if transient(&e) => break,
                Err(e) => return Err(format!("PCM capture read: {e}")),
            }
            self.encode(stream, scope)?;
        }
        Ok(p)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use cuewire::mixer::{engine::{Gains, TrackGain}, stream::Stereo};

    struct Source {
        data: VecDeque<u8>,
        chunk: usize,
    }
    impl Read for Source {
        fn read(&mut self, b: &mut [u8]) -> io::Result<usize> {
            if self.data.is_empty() { return Err(io::ErrorKind::WouldBlock.into()); }
            let n = self.chunk.min(b.len());
            self.data.read(&mut b[..n])
        }
    }
    #[derive(Default)]
    struct Gate {
        blocked: bool,
        short: Option<usize>,
        data: Vec<u8>,
    }
    impl Write for Gate {
        fn write(&mut self, b: &[u8]) -> io::Result<usize> {
            if self.blocked { return Err(io::ErrorKind::WouldBlock.into()); }
            let n = self.short.unwrap_or(b.len()).min(b.len());
            self.data.extend_from_slice(&b[..n]);
            Ok(n)
        }
        fn flush(&mut self) -> io::Result<()> { Ok(()) }
    }

    #[test]
    fn one_capture_block_produces_both_outputs_and_keeps_partial() {
        let mut io = Transport::new();
        let mut s = Stream::live(Gains::default());
        let mut input = Source { data: 0.25f32.to_le_bytes().into(), chunk: 7 };
        input.data.extend([1, 2, 3]);
        let (mut tx, mut local) = (Vec::new(), Vec::new());
        io.pump(&mut input, &mut tx, &mut local, &mut s, &mut Scope::default()).unwrap();
        assert_eq!(io.used, 3);
        assert_eq!(&io.capture[..3], &[1, 2, 3]);
        assert_eq!(tx, 0.2f32.to_le_bytes());
        assert_eq!(local, [0; 8]);
        assert_eq!(s.status().clock, 1);
    }

    #[test]
    fn a_stalled_sink_allows_only_bounded_progress_on_the_other_branch() {
        for stall_local in [true, false] {
            let mut s = Stream::live(Gains::default());
            let mut io = Transport::new();
            let mut scope = Scope::default();
            let mut input = Source { data: vec![0; 2 * OUT_FRAMES * 4].into(), chunk: 4 * FRAMES };
            let mut tx = Gate { blocked: !stall_local, ..Gate::default() };
            let mut local = Gate { blocked: stall_local, ..Gate::default() };
            let p = io.pump(&mut input, &mut tx, &mut local, &mut s, &mut scope).unwrap();
            assert_eq!(s.status().clock, OUT_FRAMES as u64);
            assert_eq!(p.send_backlog + p.local_backlog, OUT_FRAMES);
            assert_eq!(tx.data.len(), if stall_local { 4 * OUT_FRAMES } else { 0 });
            assert_eq!(local.data.len(), if stall_local { 0 } else { 8 * OUT_FRAMES });
            let p = io.pump(&mut input, &mut tx, &mut local, &mut s, &mut scope).unwrap();
            assert!(!p.input && !p.send && !p.local);
            assert_eq!(input.data.len(), OUT_FRAMES * 4);
            tx.blocked = false;
            local.blocked = false;
            io.pump(&mut input, &mut tx, &mut local, &mut s, &mut scope).unwrap();
            assert!(!io.pending());
            assert_eq!(tx.data.len(), 2 * OUT_FRAMES * 4);
            assert_eq!(local.data.len(), 2 * OUT_FRAMES * 8);
            assert_eq!(scope.cursor, (2 * OUT_FRAMES) as u64);
        }
    }

    #[test]
    fn partial_sink_writes_never_duplicate_bytes_even_after_wrap_and_pressure() {
        let frames = 24_000;
        let mut input = Source { data: VecDeque::new(), chunk: 709 };
        let mut music = Vec::new();
        let mut voice = Vec::new();
        for i in 0..frames {
            let sample = ((i % 233) as f32 - 116.) / 256.;
            input.data.extend(sample.to_le_bytes());
            voice.push(sample);
            music.push(Stereo { left: sample / 2., right: -sample / 4. });
        }
        let make = || {
            let mut s = Stream::live(Gains::default());
            let t = s.start(0, TrackGain::UNITY).unwrap();
            s.push(t, &music).unwrap();
            s.finish(t).unwrap();
            s
        };
        let (mut expected, mut actual) = (make(), make());
        let mut out = vec![Output::default(); frames];
        for (v, o) in voice.chunks(240).zip(out.chunks_mut(240)) {
            expected.render(v, o).unwrap();
        }
        let mut io = Transport::new();
        let mut scope = Scope::default();
        let mut tx = Gate { short: Some(333), ..Gate::default() };
        let mut local = Gate { short: Some(517), ..Gate::default() };
        for i in 0..3000 {
            tx.blocked = i % 11 < 2;
            local.blocked = i % 17 < 3;
            io.pump(&mut input, &mut tx, &mut local, &mut actual, &mut scope).unwrap();
            assert!(io.send.pending() <= OUT_FRAMES && io.local.pending() <= OUT_FRAMES);
            if input.data.is_empty() && !io.pending() { break; }
        }
        assert_eq!(actual.status(), expected.status());
        assert_eq!(tx.data.len(), 4 * frames);
        assert_eq!(local.data.len(), 8 * frames);
        for (i, x) in out.iter().enumerate() {
            assert_eq!(&tx.data[i*4..i*4+4], &x.virtual_mic.to_le_bytes());
            assert_eq!(&local.data[i*8..i*8+4], &x.local_left.to_le_bytes());
            assert_eq!(&local.data[i*8+4..i*8+8], &x.local_right.to_le_bytes());
        }
    }

    #[test]
    fn simultaneous_pressure_and_closed_endpoints() {
        let mut s = Stream::live(Gains::default());
        let mut io = Transport::new();
        let mut scope = Scope::default();
        let mut input = Source { data: vec![0; 8 * FRAMES].into(), chunk: 4 * FRAMES };
        let mut tx = Gate { blocked: true, ..Gate::default() };
        let mut local = Gate { blocked: true, ..Gate::default() };
        io.pump(&mut input, &mut tx, &mut local, &mut s, &mut scope).unwrap();
        assert_eq!(s.status().clock, FRAMES as u64);
        tx.blocked = false;
        tx.short = Some(0);
        assert!(io.pump(&mut input, &mut tx, &mut local, &mut s, &mut scope).is_err());
        assert!(Transport::new().pump(&mut io::empty(), &mut tx, &mut local,
                                     &mut s, &mut scope).is_err());
    }
}
