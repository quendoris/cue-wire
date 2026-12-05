//! Incremental little-endian f32 stereo PCM adapter for the M8 stream.
//! External decoder/resampler must produce interleaved L,R at 48kHz.
//! This module does not launch a decoder, infer format or perform resampling.
use super::stream::{self, Stereo, Stream, Ticket, MAX_BLOCK};

pub const FRAME_BYTES: usize=8;
pub const MAX_FEED: usize=MAX_BLOCK*FRAME_BYTES;

#[derive(Debug,Clone,Copy,PartialEq,Eq)]
pub enum Error {
    FeedTooLarge, PartialFrameAtEof, Stream(stream::Error),
}
impl From<stream::Error> for Error {
    fn from(e:stream::Error)->Self { Self::Stream(e) }
}

pub struct Decoder {
    ticket:Ticket,
    partial:[u8;FRAME_BYTES],
    used:usize,
}
impl Decoder {
    pub fn new(ticket:Ticket)->Self {
        Self {ticket,partial:[0;FRAME_BYTES],used:0}
    }
    pub fn pending_bytes(&self)->usize {self.used}
    /// Largest safe next read in bytes. A caller must not read beyond
    /// this amount from a pipe; zero means apply backpressure.
    pub fn read_budget(&self,stream:&Stream)->Result<usize,Error> {
        let free=stream.writable(self.ticket)?.min(MAX_BLOCK);
        if free==0 {return Ok(0);}
        Ok(free*FRAME_BYTES-self.used)
    }
    /// All-or-nothing feed: partial bytes, source queue and playback
    /// state remain unchanged on failure. No heap allocation.
    pub fn feed(&mut self,stream:&mut Stream,bytes:&[u8])->Result<usize,Error> {
        if bytes.len()>MAX_FEED {return Err(Error::FeedTooLarge);}
        let free=stream.writable(self.ticket)?;
        let expected=(self.used+bytes.len())/FRAME_BYTES;
        if expected>free {return Err(Error::Stream(stream::Error::BufferFull));}
        let mut partial=self.partial;
        let mut used=self.used;
        let mut frames=[Stereo::default();MAX_BLOCK];
        let mut count=0;
        for &b in bytes {
            partial[used]=b;
            used+=1;
            if used==FRAME_BYTES {
                frames[count]=Stereo{
                    left:f32::from_le_bytes(partial[..4].try_into().unwrap()),
                    right:f32::from_le_bytes(partial[4..].try_into().unwrap()),
                };
                count+=1;
                used=0;
            }
        }
        stream.push(self.ticket,&frames[..count])?;
        self.partial=partial;
        self.used=used;
        Ok(count)
    }
    /// Only after the external decoder exits successfully. EOF is not
    /// an underrun. Truncated input is refused, not padded silently.
    pub fn finish(&self,stream:&mut Stream)->Result<(),Error> {
        if self.used!=0 {return Err(Error::PartialFrameAtEof);}
        stream.finish(self.ticket)?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mixer::{engine::{Gains,TrackGain,Output},stream::{PREFILL,FADE,MAX_BUFFER,State}};
    fn make()->(Stream,Decoder) {
        let mut s=Stream::new(Gains::default());
        let t=s.start(4,TrackGain::UNITY).unwrap();
        (s,Decoder::new(t))
    }
    fn raw(n:usize)->Vec<u8> {
        (0..n).flat_map(|i| {
            let x=(i%31) as f32/32.;
            [x.to_le_bytes(),(-x/2.).to_le_bytes()].concat()
        }).collect()
    }
    #[test]
    fn fragmented_bytes_produce_identical_pcm_and_state() {
        let (mut a,mut da)=make();
        let (mut b,mut db)=make();
        let bytes=raw(PREFILL);
        assert_eq!(da.feed(&mut a,&bytes),Ok(PREFILL));
        for chunk in bytes.chunks(13) {db.feed(&mut b,chunk).unwrap();}
        assert_eq!(da.pending_bytes(),0);
        assert_eq!(db.pending_bytes(),0);
        da.finish(&mut a).unwrap();
        db.finish(&mut b).unwrap();
        let voice=[0.125;PREFILL];
        let mut x=[Output::default();PREFILL];
        let mut y=x;
        a.render(&voice,&mut x).unwrap();
        b.render(&voice,&mut y).unwrap();
        assert_eq!(x,y);
        assert_eq!(a.status(),b.status());
        assert_eq!(a.status().state,State::Idle);
    }
    #[test]
    fn little_endian_stereo_order_and_signed_values() {
        let (mut s,mut d)=make();
        let bytes=[0.5_f32.to_le_bytes(),(-0.25_f32).to_le_bytes()].concat();
        for _ in 0..PREFILL {d.feed(&mut s,&bytes).unwrap();}
        let mut out=[Output::default();FADE];
        s.render(&[0.;FADE],&mut out).unwrap();
        let x=out[FADE-1];
        assert_eq!(x.local_left,0.225);
        assert_eq!(x.local_right,-0.1125);
        assert!(x.music_send_pre>0.);
    }
    #[test]
    fn backpressure_and_partial_frame_budget() {
        let (mut s,mut d)=make();
        assert_eq!(d.feed(&mut s,&[0;3]),Ok(0));
        assert_eq!(d.read_budget(&s),Ok(MAX_FEED-3));
        let data=vec![0;MAX_FEED-3];
        d.feed(&mut s,&data).unwrap();
        assert_eq!(d.pending_bytes(),0);
        for _ in 1..MAX_BUFFER/MAX_BLOCK {d.feed(&mut s,&vec![0;MAX_FEED]).unwrap();}
        assert_eq!(s.status().queued,MAX_BUFFER);
        assert_eq!(d.read_budget(&s),Ok(0));
        assert_eq!(d.feed(&mut s,&[0;8]),Err(Error::Stream(stream::Error::BufferFull)));
        assert_eq!(d.pending_bytes(),0);
        let mut out=[Output::default();1];
        s.render(&[0.],&mut out).unwrap();
        assert_eq!(d.read_budget(&s),Ok(8));
        assert_eq!(d.feed(&mut s,&[0;8]),Ok(1));
    }
    #[test]
    fn nonfinite_frame_does_not_consume_partial_prefix() {
        let (mut s,mut d)=make();
        d.feed(&mut s,&[0,0]).unwrap();
        // Completes +Inf in the left channel, zero in the right.
        assert_eq!(d.feed(&mut s,&[128,127,0,0,0,0]),
                   Err(Error::Stream(stream::Error::InvalidMusic(0))));
        assert_eq!(d.pending_bytes(),2);
        assert_eq!(s.status().queued,0);
        assert_eq!(d.feed(&mut s,&[0;6]),Ok(1));
    }
    #[test]
    fn truncated_eof_is_refused_and_old_decoder_cannot_feed_new_cue() {
        let (mut s,mut d)=make();
        d.feed(&mut s,&[0;7]).unwrap();
        assert_eq!(d.finish(&mut s),Err(Error::PartialFrameAtEof));
        d.feed(&mut s,&[0]).unwrap();
        d.finish(&mut s).unwrap();
        assert_eq!(d.feed(&mut s,&[]),Err(Error::Stream(stream::Error::AlreadyFinished)));
        s.start(5,TrackGain::UNITY).unwrap();
        assert_eq!(d.feed(&mut s,&[0;8]),Err(Error::Stream(stream::Error::StaleTicket)));
        assert_eq!(s.status().queued,0);
    }
    #[test]
    fn oversized_feed_refused_without_mutation() {
        let (mut s,mut d)=make();
        assert_eq!(d.feed(&mut s,&vec![0;MAX_FEED+1]),Err(Error::FeedTooLarge));
        assert_eq!(d.pending_bytes(),0);
        assert_eq!(s.status().queued,0);
    }
}
