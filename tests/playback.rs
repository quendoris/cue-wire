//! Use a logical 48 kHz clock. No sleep, device or real-time priority.
use cuewire::mixer::{
    engine::{Gains, Output, TrackGain},
    pcm_stream::Decoder,
    stream::{Error, State, Stereo, Stream, FADE, LIVE_BUFFER, MAX_BLOCK, MAX_BUFFER, PREFILL},
};

fn render(s: &mut Stream, frames: usize) -> Vec<Output> {
    let mut out = vec![Output::default(); frames];
    for block in out.chunks_mut(240) {
        s.render(&[0.125; 240][..block.len()], block).unwrap();
    }
    out
}

fn pause(mut s: Stream, capacity: usize) -> (u64, u64) {
    let ticket = s.start(1, TrackGain::UNITY).unwrap();
    let mut decoder = Decoder::new(ticket);
    let input = [0.25f32.to_le_bytes(), 0.125f32.to_le_bytes()].concat().repeat(MAX_BLOCK);
    // The first burst is just enough to start playback.
    decoder.feed(&mut s, &input[..PREFILL * 8]).unwrap();
    assert_eq!(render(&mut s, FADE).last().unwrap().local_left, 0.1125);
    assert_eq!(s.status().state, State::Playing);
    while decoder.read_budget(&s).unwrap() > 0 {
        let n = decoder.read_budget(&s).unwrap();
        decoder.feed(&mut s, &input[..n]).unwrap();
    }
    assert_eq!(s.status().queued, capacity);
    assert_eq!(s.push(ticket, &[Stereo::default()]), Err(Error::BufferFull));
    // No new decoder input for 800 ms. The microphone keeps running.
    let out = render(&mut s, 38_400);
    assert_eq!(s.status().clock, FADE as u64 + 38_400);
    assert!(out.iter().all(|x| x.voice_send_pre == 0.1));
    let uninterrupted = out.iter().filter(|x| x.local_left == 0.1125 &&
        x.local_right == 0.05625 && x.music_send_pre == 0.1875 * 0.35 * 0.8).count();
    (s.status().underruns, uninterrupted as u64)
}

#[test]
fn a_decoder_pause_does_not_interrupt_a_primed_live_cue() {
    assert_eq!(pause(Stream::new(Gains::default()), MAX_BUFFER), (1, 4_800));
    assert_eq!(pause(Stream::live(Gains::default()), LIVE_BUFFER), (0, 38_400));
}

#[test]
fn full_live_reserve_is_discarded_on_stop_and_replacement() {
    let mut s = Stream::live(Gains::default());
    for replace in [false, true] {
        let t = s.start(1, TrackGain::UNITY).unwrap();
        s.push(t, &vec![Stereo{left:0.25,right:0.125}; LIVE_BUFFER]).unwrap();
        render(&mut s, FADE);
        let next = if replace {
            Some(s.start(2, TrackGain::UNITY).unwrap())
        } else {
            s.stop();
            None
        };
        assert_eq!(s.status().queued, 0);
        assert_eq!(s.finish(t), Err(Error::StaleTicket));
        if let Some(u) = next {
            s.push(u, &[Stereo{left:-0.25,right:0.}; PREFILL]).unwrap();
        }
        assert_eq!(render(&mut s, FADE).last().unwrap().local_left, 0.);
        let out = render(&mut s, FADE);
        assert_eq!(out.last().unwrap().local_left, if replace { -0.1125 } else { 0. });
        assert!(out.iter().all(|x| x.voice_send_pre == 0.1));
    }
}
