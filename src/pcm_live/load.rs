//! Optional end-to-end test of the live poll loop. Use real OS pipes and
//! FFmpeg. Only the PipeWire endpoints and graph are replaced by fixtures.
use super::*;
use cuewire::mixer::stream::Stereo;
use std::{fs, path::{Path, PathBuf}, thread};

struct Fixture(PathBuf);
impl Drop for Fixture {
    fn drop(&mut self) { let _ = fs::remove_dir_all(&self.0); }
}

fn sink(file: &Path) -> (Owned, ChildStdin) {
    let mut child = Owned(Command::new("cat").stdin(Stdio::piped())
        .stdout(fs::File::create_new(file).unwrap()).spawn().unwrap());
    let pipe = child.0.stdin.take().unwrap();
    pipe_setup(pipe.as_raw_fd()).unwrap();
    (child, pipe)
}

#[test]
#[ignore = "requires FFmpeg, Python and coreutils, generates brief CPU competition"]
fn playback_under_load() {
    const N: usize = 76_800; // 300 capture quanta, 1.6 s
    let root = std::env::temp_dir().join(format!("cuewire-load-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let _fixture = Fixture(root.clone());
    let path = root.join("pattern.wav");
    assert!(Command::new("python3").args(["-c", r#"
import struct, sys, wave
with wave.open(sys.argv[1], 'wb') as f:
    f.setparams((1, 2, 48000, 0, 'NONE', ''))
    f.writeframes(b''.join(struct.pack('<h', (i%251-125)*64) for i in range(76800)))
"#]).arg(&path).status().unwrap().success());
    let mut capture_child = Owned(Command::new("cat").stdin(Stdio::piped())
        .stdout(Stdio::piped()).spawn().unwrap());
    let input = capture_child.0.stdout.take().unwrap();
    pipe_setup(input.as_raw_fd()).unwrap();
    let mut feed = capture_child.0.stdin.take().unwrap();
    let (send_child, send) = sink(&root.join("send"));
    let (local_child, local) = sink(&root.join("local"));
    let now = Instant::now();
    let mut p = Pcm {
        capture_child, input, send_child, send, local_child, local,
        stream: Stream::live(Gains::default()), decoder: None, normalization: None,
        transport: Transport::new(), playback: Playback::default(), scope: Scope::default(),
        graph_args: vec![], check: None, check_started: now, last_check: now,
        last_input: now, last_send: now, last_local: now,
    };
    p.play(0, &path).unwrap();
    while p.wants_music() {
        assert!(now.elapsed() < Duration::from_secs(8));
        p.refill();
        p.wait_for_io().unwrap();
    }
    assert!(p.stream.status().queued > LIVE_BUFFER - MAX_BLOCK);

    // Only the test children do this work. They also exit on their own after 2 s.
    let _load: Vec<_> = (0..2).map(|_| Owned(Command::new("python3").args(["-c",
        "import time\nend=time.monotonic()+2\nwhile time.monotonic()<end: pass"])
        .spawn().unwrap())).collect();
    let start = Instant::now();
    p.last_input = start;
    p.last_send = start;
    p.last_local = start;
    let producer = thread::spawn(move || {
        let block = 0.125f32.to_le_bytes().repeat(256);
        for i in 0..N/256 {
            let target = start + Duration::from_nanos((i * 256) as u64 * 1_000_000_000 / 48_000);
            thread::sleep(target.saturating_duration_since(Instant::now()));
            feed.write_all(&block).unwrap();
        }
        feed // keep capture open through the final drain
    });
    while p.stream.status().clock < N as u64 || p.transport.pending() {
        assert!(start.elapsed() < Duration::from_secs(8));
        p.last_check = Instant::now(); // no physical graph in this fixture
        p.poll().unwrap();
        p.wait_for_io().unwrap();
    }
    let _keep_alive = producer.join().unwrap();
    assert_eq!(p.stream.status().underruns, 0);
    assert_eq!(p.stream.status().clock, N as u64);
    assert_eq!(p.active(), None);
    // Read exactly what the two consumers accepted, after they drain the pipes.
    while fs::metadata(root.join("send")).unwrap().len() < (4*N) as u64 ||
          fs::metadata(root.join("local")).unwrap().len() < (8*N) as u64 {
        assert!(start.elapsed() < Duration::from_secs(8));
        thread::sleep(Duration::from_millis(2));
    }
    let send = fs::read(root.join("send")).unwrap();
    let local = fs::read(root.join("local")).unwrap();
    assert_eq!((send.len(), local.len()), (N*4, N*8));
    let mut reference = Stream::new(Gains::default());
    let t = reference.start(0, TrackGain::UNITY).unwrap();
    let mut out = [Output::default(); MAX_BLOCK];
    for a in (0..N).step_by(MAX_BLOCK) {
        let music: Vec<_> = (a..a+MAX_BLOCK).map(|i| {
            let x = ((i%251) as f32 - 125.) / 512.;
            Stereo { left: x, right: x }
        }).collect();
        reference.push(t, &music).unwrap();
        if a+MAX_BLOCK == N { reference.finish(t).unwrap(); }
        reference.render(&[0.125; MAX_BLOCK], &mut out).unwrap();
        for (j, x) in out.iter().enumerate() {
            let i = a+j;
            assert_eq!(&send[i*4..i*4+4], &x.virtual_mic.to_le_bytes());
            assert_eq!(&local[i*8..i*8+4], &x.local_left.to_le_bytes());
            assert_eq!(&local[i*8+4..i*8+8], &x.local_right.to_le_bytes());
        }
    }
    println!("playback PASS {N} frames under CPU load, both outputs byte-exact");
}
