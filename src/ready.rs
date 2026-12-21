//! Small Linux poll(2) wrapper shared by control and live audio waits.
use std::{io, os::fd::{AsRawFd, BorrowedFd}};

#[derive(Clone, Copy)]
pub enum Interest<'a> {
    Read(BorrowedFd<'a>),
    Write(BorrowedFd<'a>),
    Ignore,
}

#[repr(C)]
struct PollFd {
    fd: i32,
    events: i16,
    revents: i16,
}
unsafe extern "C" {
    fn poll(fds: *mut PollFd, nfds: std::ffi::c_ulong, timeout: i32) -> i32;
}

/// Only wake the owner. Its next nonblocking operation handles EOF and errors.
pub fn wait<const N: usize>(interests: [Interest<'_>; N], timeout_ms: i32) -> io::Result<bool> {
    let mut fds = interests.map(|interest| {
        let (fd, events) = match interest {
            Interest::Read(fd) => (fd.as_raw_fd(), 1),  // POLLIN
            Interest::Write(fd) => (fd.as_raw_fd(), 4), // POLLOUT
            Interest::Ignore => (-1, 0),
        };
        PollFd { fd, events, revents: 0 }
    });
    // SAFETY: the borrowed descriptors outlive the call. fds contains N
    // initialized, writable pollfd entries with the Linux C layout.
    let count = unsafe { poll(fds.as_mut_ptr(), N as std::ffi::c_ulong, timeout_ms) };
    if count < 0 { Err(io::Error::last_os_error()) } else { Ok(count > 0) }
}

#[cfg(test)]
mod tests {
    use super::{wait, Interest::*};
    use std::{io::{Read as _, Write as _}, os::{fd::AsFd, unix::net::UnixStream}};

    #[test]
    fn wait_for_input_writable_output_and_hangup() {
        let (mut tx, mut rx) = UnixStream::pair().unwrap();
        assert!(!wait([Read(rx.as_fd()), Ignore], 0).unwrap());
        assert!(wait([Write(tx.as_fd()), Ignore], 0).unwrap());
        tx.write_all(&[3]).unwrap();
        assert!(wait([Read(rx.as_fd())], 0).unwrap());
        rx.read_exact(&mut [0]).unwrap();
        drop(tx);
        assert!(wait([Read(rx.as_fd())], 0).unwrap());
    }
}
