//! The bounded, single-threaded socket driver for the sans-IO server.
//!
//! One poll turn has a fixed order: stop check, backend turn, accepts, reads, timers, then
//! writes. Every socket is non-blocking, every operation has a per-turn bound, and one
//! connection owns exactly one `UnixStream`. The driver never binds or spawns; `SIGTERM`
//! is received through `signalfd` in this loop.

#![allow(unsafe_code)]

use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, IoSlice, Read, Write};
use std::os::fd::{FromRawFd, OwnedFd};
use std::os::unix::fs::MetadataExt;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

use rustix::event::{poll, PollFd, PollFlags, Timespec};

use hostobs_kernel::activation::peer_credentials_raw;
use hostobs_serve::backend::Turn;
use hostobs_serve::conn::{CgroupKey, Peer};
use hostobs_serve::hub::ConnId;
use hostobs_serve::limits::Level;
use hostobs_serve::query::QueryBackend;
use hostobs_serve::server::{Accept, Server};

/// The longest one poll call waits, in milliseconds.
const TURN_MS: u64 = 100;
/// The most requests accepted from one readable listener in one turn.
const ACCEPTS_PER_TURN: usize = 8;
/// The largest read from one connection in one turn.
const READ_CHUNK: usize = 64 * 1024;
/// The most queued bytes written to one connection in one turn.
const WRITE_BUDGET: usize = 256 * 1024;

const EVENTFD_BYTES: usize = 8;
const NS_PER_MS: u64 = 1_000_000;
const UCRED_LEN: usize = 12;
const MAX_COMM_BYTES: usize = 16;
const MAX_CGROUP_BYTES: usize = 4 * 1024;
const MAX_CGROUP_DEPTH: usize = 64;
const SIGTERM: i32 = 15;
const SIG_BLOCK: i32 = 0;
const SFD_CLOEXEC: i32 = 0o2000000;
const SFD_NONBLOCK: i32 = 0o4000;

/// Linux libc's fixed-size signal set ABI.
#[repr(C)]
struct SignalSet {
    words: [u64; 16],
}

extern "C" {
    fn sigemptyset(set: *mut SignalSet) -> i32;
    fn sigaddset(set: *mut SignalSet, signal: i32) -> i32;
    fn pthread_sigmask(how: i32, set: *const SignalSet, old_set: *mut SignalSet) -> i32;
    fn signalfd(fd: i32, set: *const SignalSet, flags: i32) -> i32;
}

/// Block `SIGTERM` and return a non-blocking descriptor for it.
///
/// Call this before spawning the sampler: POSIX threads inherit the creator's signal mask,
/// so every probe thread keeps the signal blocked and process-directed `SIGTERM` is queued for
/// this descriptor instead of taking the default action.
pub(crate) fn signal_fd() -> io::Result<OwnedFd> {
    let mut set = SignalSet { words: [0; 16] };
    // SAFETY: SignalSet matches Linux libc's 128-byte, 8-byte-aligned sigset_t ABI. The
    // functions receive valid pointers to this live object; pthread_sigmask returns its error
    // number directly, and signalfd returns either a new fd or -1 with errno set.
    let (empty_result, add_result, mask_result, fd) = unsafe {
        let empty = sigemptyset(&mut set);
        let add = if empty == 0 {
            sigaddset(&mut set, SIGTERM)
        } else {
            -1
        };
        let mask = if empty == 0 && add == 0 {
            pthread_sigmask(SIG_BLOCK, &set, std::ptr::null_mut())
        } else {
            -1
        };
        let fd = if empty == 0 && add == 0 && mask == 0 {
            signalfd(-1, &set, SFD_CLOEXEC | SFD_NONBLOCK)
        } else {
            -1
        };
        (empty, add, mask, fd)
    };
    if empty_result != 0 || add_result != 0 {
        return Err(io::Error::last_os_error());
    }
    if mask_result != 0 {
        return Err(io::Error::from_raw_os_error(mask_result));
    }
    if fd < 0 {
        return Err(io::Error::last_os_error());
    }
    // SAFETY: successful signalfd returns a new descriptor owned by this call.
    Ok(unsafe { OwnedFd::from_raw_fd(fd) })
}

struct Open {
    stream: UnixStream,
    read_open: bool,
}

#[derive(Clone, Copy)]
enum PollKey {
    Wake,
    Signal,
    Listener(usize),
    Connection(ConnId),
}

#[derive(Default)]
struct Ready {
    wake: bool,
    signal: bool,
    listeners: BTreeSet<usize>,
    reads: BTreeSet<ConnId>,
    broken: BTreeSet<ConnId>,
}

fn io_error(error: rustix::io::Errno) -> io::Error {
    io::Error::from_raw_os_error(error.raw_os_error())
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum PeerCredentialError {
    InvalidLength,
    NegativePid,
}

fn decode_ucred(
    bytes: &[u8],
    returned_len: usize,
) -> Result<(u32, Option<u32>), PeerCredentialError> {
    if returned_len != UCRED_LEN || bytes.len() != UCRED_LEN {
        return Err(PeerCredentialError::InvalidLength);
    }

    let pid = i32::from_ne_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]);
    if pid < 0 {
        return Err(PeerCredentialError::NegativePid);
    }
    let uid = u32::from_ne_bytes([bytes[4], bytes[5], bytes[6], bytes[7]]);
    let pid = if pid == 0 {
        None
    } else {
        Some(u32::try_from(pid).map_err(|_| PeerCredentialError::NegativePid)?)
    };
    Ok((uid, pid))
}

fn read_bounded(path: &Path, max_bytes: usize) -> Option<Vec<u8>> {
    let file = std::fs::File::open(path).ok()?;
    read_bounded_from(file, max_bytes)
}

fn read_bounded_from(reader: impl Read, max_bytes: usize) -> Option<Vec<u8>> {
    let read_limit = u64::try_from(max_bytes).ok()?.checked_add(1)?;
    let mut bytes = Vec::with_capacity(max_bytes.min(4096));
    reader.take(read_limit).read_to_end(&mut bytes).ok()?;
    (bytes.len() <= max_bytes).then_some(bytes)
}

fn parse_comm(bytes: &[u8]) -> Option<String> {
    let bytes = bytes.strip_suffix(b"\n").unwrap_or(bytes);
    let comm = std::str::from_utf8(bytes).ok()?;
    (!comm.chars().any(char::is_control)).then(|| comm.to_owned())
}

fn unified_cgroup_path(contents: &str) -> Option<PathBuf> {
    let mut paths = contents
        .lines()
        .filter_map(|line| line.strip_prefix("0::/"));
    let relative = Path::new(paths.next()?);
    if paths.next().is_some()
        || relative.is_absolute()
        || relative
            .components()
            .any(|component| matches!(component, Component::ParentDir))
    {
        return None;
    }
    if relative.components().count() > MAX_CGROUP_DEPTH {
        return None;
    }
    Some(relative.to_path_buf())
}

fn read_cgroup_key(
    proc_cgroup: &Path,
    cgroup_root: &Path,
    file_identity: impl FnMut(&Path) -> io::Result<(u64, u64, bool)>,
) -> Option<CgroupKey> {
    let file = std::fs::File::open(proc_cgroup).ok()?;
    read_cgroup_key_from(file, cgroup_root, file_identity)
}

fn read_cgroup_key_from(
    proc_cgroup: impl Read,
    cgroup_root: &Path,
    mut file_identity: impl FnMut(&Path) -> io::Result<(u64, u64, bool)>,
) -> Option<CgroupKey> {
    let bytes = read_bounded_from(proc_cgroup, MAX_CGROUP_BYTES)?;
    let contents = std::str::from_utf8(&bytes).ok()?;
    let relative = unified_cgroup_path(contents)?;
    if relative
        .components()
        .any(|component| !matches!(component, Component::Normal(_)))
    {
        return None;
    }
    let (root_dev, root_inode, root_is_dir) = file_identity(cgroup_root).ok()?;
    if !root_is_dir {
        return None;
    }
    let mut target = cgroup_root.to_path_buf();
    let mut identity = (root_dev, root_inode, true);
    for component in relative.components() {
        let Component::Normal(name) = component else {
            return None;
        };
        target.push(name);
        identity = file_identity(&target).ok()?;
        if !identity.2 {
            return None;
        }
    }
    let (target_dev, inode, _) = identity;
    (target_dev != 0 && inode != 0 && target_dev == root_dev).then_some(CgroupKey {
        dev: target_dev,
        inode,
    })
}

fn cgroup_path_identity(path: &Path) -> io::Result<(u64, u64, bool)> {
    let metadata = std::fs::symlink_metadata(path)?;
    Ok((metadata.dev(), metadata.ino(), metadata.is_dir()))
}

fn peer_labels(
    pid: u32,
    proc_root: &Path,
    cgroup_root: &Path,
) -> (Option<String>, Option<CgroupKey>) {
    let pid_root = proc_root.join(pid.to_string());
    let comm =
        read_bounded(&pid_root.join("comm"), MAX_COMM_BYTES).and_then(|bytes| parse_comm(&bytes));
    let cgroup = read_cgroup_key(&pid_root.join("cgroup"), cgroup_root, cgroup_path_identity);
    (comm, cgroup)
}

fn peer_from_ucred(
    bytes: &[u8],
    returned_len: usize,
    proc_root: &Path,
    cgroup_root: &Path,
) -> Option<Peer> {
    let (uid, pid) = decode_ucred(bytes, returned_len).ok()?;
    let (comm, cgroup) = pid
        .map(|pid| peer_labels(pid, proc_root, cgroup_root))
        .unwrap_or_default();
    Some(Peer {
        uid,
        pid,
        comm,
        cgroup,
    })
}

fn peer(stream: &UnixStream, proc_root: &Path, cgroup_root: &Path) -> Option<Peer> {
    let (bytes, returned_len) = peer_credentials_raw(stream).ok()?;
    peer_from_ucred(
        &bytes,
        usize::try_from(returned_len).ok()?,
        proc_root,
        cgroup_root,
    )
}

/// Where the advisory peer label is read from.
#[derive(Clone, Copy)]
struct PeerRoots<'a> {
    proc: &'a Path,
    cgroup: &'a Path,
}

fn accept_ready<B: Turn + QueryBackend>(
    server: &mut Server<B>,
    listeners: &mut [(Level, UnixListener)],
    sockets: &mut BTreeMap<ConnId, Open>,
    ready: &BTreeSet<usize>,
    skip_next: &mut BTreeSet<usize>,
    roots: PeerRoots<'_>,
    now_ns: u64,
) {
    for &index in ready {
        let Some((level, listener)) = listeners.get_mut(index) else {
            continue;
        };
        for _ in 0..ACCEPTS_PER_TURN {
            match listener.accept() {
                Ok((stream, _address)) => {
                    if stream.set_nonblocking(true).is_err() {
                        continue;
                    }
                    let peer = peer(&stream, roots.proc, roots.cgroup);
                    match server.accept(*level, peer, now_ns) {
                        Accept::Accepted(id) => {
                            sockets.insert(
                                id,
                                Open {
                                    stream,
                                    read_open: true,
                                },
                            );
                        }
                        Accept::Refused => drop(stream),
                    }
                }
                Err(error)
                    if error.kind() == io::ErrorKind::WouldBlock
                        || error.kind() == io::ErrorKind::Interrupted
                        || error.raw_os_error()
                            == Some(rustix::io::Errno::CONNABORTED.raw_os_error()) =>
                {
                    if error.kind() == io::ErrorKind::WouldBlock {
                        break;
                    }
                }
                Err(_) => {
                    skip_next.insert(index);
                    break;
                }
            }
        }
    }
}

fn drop_finished(sockets: &mut BTreeMap<ConnId, Open>, ids: &[ConnId]) {
    for id in ids {
        sockets.remove(id);
    }
}

fn drain_wake(wake: &OwnedFd) -> io::Result<()> {
    let mut token = [0u8; EVENTFD_BYTES];
    loop {
        match rustix::io::read(wake, &mut token) {
            Ok(EVENTFD_BYTES) => return Ok(()),
            Ok(_) => {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "eventfd read did not return eight bytes",
                ));
            }
            Err(error) if error == rustix::io::Errno::INTR => {}
            Err(error) if error == rustix::io::Errno::AGAIN => return Ok(()),
            Err(error) => return Err(io_error(error)),
        }
    }
}

fn read_ready<B: Turn + QueryBackend>(
    server: &mut Server<B>,
    sockets: &mut BTreeMap<ConnId, Open>,
    ready: &BTreeSet<ConnId>,
    buffer: &mut [u8],
    now_ns: u64,
) {
    for &id in ready {
        if server.is_closed(id) {
            continue;
        }
        let Some(open) = sockets.get_mut(&id) else {
            continue;
        };
        if !open.read_open {
            continue;
        }
        match open.stream.read(buffer) {
            Ok(0) => {
                open.read_open = false;
                server.on_eof(id, now_ns);
            }
            Ok(count) => server.on_bytes(id, buffer.get(..count).unwrap_or_default(), now_ns),
            Err(error) if error.kind() == io::ErrorKind::WouldBlock => {}
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(_) => {
                server.finish(id);
                sockets.remove(&id);
            }
        }
    }
}

fn write_final(sockets: &mut BTreeMap<ConnId, Open>, id: ConnId, bytes: &[u8]) {
    if let Some(open) = sockets.get_mut(&id) {
        let _ = open.stream.write(bytes);
    }
}

fn finish_if_closed<B: Turn + QueryBackend>(
    server: &mut Server<B>,
    sockets: &mut BTreeMap<ConnId, Open>,
    id: ConnId,
) -> bool {
    if !server.is_closed(id) {
        return false;
    }
    if let Some(final_bytes) = server.take_final(id) {
        write_final(sockets, id, &final_bytes);
    }
    server.finish(id);
    sockets.remove(&id);
    true
}

fn write_ready<B: Turn + QueryBackend>(
    server: &mut Server<B>,
    sockets: &mut BTreeMap<ConnId, Open>,
    now_ns: u64,
) {
    let ids: Vec<ConnId> = sockets.keys().copied().collect();
    for id in ids {
        if finish_if_closed(server, sockets, id) {
            continue;
        }

        let mut budget = WRITE_BUDGET;
        loop {
            if budget == 0 {
                break;
            }
            let written = {
                let Some(open) = sockets.get_mut(&id) else {
                    break;
                };
                let Some([first, second]) = server.output(id, now_ns) else {
                    break;
                };
                let first_len = first.len().min(budget);
                let second_len = second.len().min(budget.saturating_sub(first_len));
                let slices = [
                    IoSlice::new(first.get(..first_len).unwrap_or_default()),
                    IoSlice::new(second.get(..second_len).unwrap_or_default()),
                ];
                if first_len == 0 && second_len == 0 {
                    break;
                }
                open.stream.write_vectored(&slices)
            };
            match written {
                Ok(0) => break,
                Ok(count) => {
                    server.wrote(id, count, now_ns);
                    budget = budget.saturating_sub(count);
                }
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => break,
                Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                Err(_) => {
                    server.finish(id);
                    sockets.remove(&id);
                    break;
                }
            }
        }
        finish_if_closed(server, sockets, id);
    }
}

fn finish_broken<B: Turn + QueryBackend>(
    server: &mut Server<B>,
    sockets: &mut BTreeMap<ConnId, Open>,
    broken: &BTreeSet<ConnId>,
) {
    for id in broken {
        if sockets.contains_key(id) {
            server.finish(*id);
            sockets.remove(id);
        }
    }
}

fn graceful_stop<B: Turn + QueryBackend>(
    server: &mut Server<B>,
    sockets: &mut BTreeMap<ConnId, Open>,
) {
    let swept = server.shutdown();
    drop_finished(sockets, &swept);
    for id in server.ids() {
        if let Some(final_bytes) = server.take_final(id) {
            write_final(sockets, id, &final_bytes);
        }
        server.finish(id);
    }
    sockets.clear();
    // Every connection is finished, so the backend may publish what it buffered (the probe seals
    // its store) after the last `connection_closed`, once per process and on both stop causes.
    server.stopped();
}

pub(crate) struct PollDescriptors {
    pub(crate) wake: OwnedFd,
    pub(crate) signal: OwnedFd,
}

/// Why the loop stopped, recorded where the stop flag was set.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum StopCause {
    /// The sampler's guard (a panic or a return) requested the stop.
    Internal,
    /// A `SIGTERM` was the transition that set the stop flag.
    Signal,
}

impl StopCause {
    /// The process exit status this cause maps to: a `SIGTERM` stop is the operator's requested
    /// graceful stop (0), while an internal stop is a failure (`Restart=on-failure`).
    pub(crate) fn exit_status(self) -> i32 {
        match self {
            StopCause::Internal => 1,
            StopCause::Signal => 0,
        }
    }
}

// The loop is handed its eight facts as they arrive from `serve` (the server, the activated
// listeners, the two descriptors, the stop flag with the cause recorded where it was set, and
// the two paths plus the clock it reads each turn). Bundling them into a struct here buys nothing
// but a second type to read alongside this one; the count is the cost of `run` owning the loop.
#[allow(clippy::too_many_arguments)]
/// Serve the activated listeners until a stop is requested; return the recorded cause.
///
/// `now_ns` is called once for every served turn and once for an internal stop turn. A stop
/// observed at the top of a turn closes every connection with `shutting-down`, gives each held final
/// frame one non-blocking write, releases every socket, and then makes the one `Backend::stopped`
/// call that lets the backend publish buffered state (the probe seals its store there).
///
/// The cause comes from the flag recorded where the stop was requested, never from the signal
/// descriptor's readiness: a `SIGTERM` queued after an internal stop leaves the descriptor readable
/// while the stop remains internal.
///
/// # Errors
///
/// An error polling the wake or signal descriptor. Socket errors are local to the connection
/// and finish it without stopping the process.
pub(crate) fn run<B: Turn + QueryBackend>(
    mut server: Server<B>,
    mut listeners: Vec<(Level, UnixListener)>,
    descriptors: PollDescriptors,
    stop: Arc<AtomicBool>,
    signal_cause: Arc<AtomicBool>,
    proc_root: &Path,
    cgroup_root: &Path,
    now_ns: &mut dyn FnMut() -> u64,
) -> io::Result<StopCause> {
    let timeout = Timespec {
        tv_sec: i64::try_from(TURN_MS / 1_000).unwrap_or(i64::MAX),
        tv_nsec: i64::try_from((TURN_MS % 1_000).saturating_mul(NS_PER_MS)).unwrap_or(i64::MAX),
    };
    let mut sockets: BTreeMap<ConnId, Open> = BTreeMap::new();
    let mut read_buffer = vec![0u8; READ_CHUNK];
    let mut skip_next = BTreeSet::new();

    loop {
        let mut ready = Ready::default();
        {
            let skipped = std::mem::take(&mut skip_next);
            let mut fds = Vec::with_capacity(
                1usize
                    .saturating_add(1)
                    .saturating_add(listeners.len())
                    .saturating_add(sockets.len()),
            );
            let mut keys = Vec::with_capacity(fds.capacity());

            fds.push(PollFd::new(&descriptors.wake, PollFlags::IN));
            keys.push(PollKey::Wake);

            fds.push(PollFd::new(&descriptors.signal, PollFlags::IN));
            keys.push(PollKey::Signal);

            for (index, (_level, listener)) in listeners.iter().enumerate() {
                if skipped.contains(&index) {
                    continue;
                }
                fds.push(PollFd::new(listener, PollFlags::IN));
                keys.push(PollKey::Listener(index));
            }

            for (&id, open) in &sockets {
                let mut events = PollFlags::empty();
                if open.read_open {
                    events |= PollFlags::IN;
                }
                let has_output = server.hub().queued(id) != hostobs_serve::hub::Pools::default();
                if has_output {
                    events |= PollFlags::OUT;
                }
                if events.is_empty() {
                    continue;
                }
                fds.push(PollFd::new(&open.stream, events));
                keys.push(PollKey::Connection(id));
            }

            match poll(&mut fds, Some(&timeout)) {
                Ok(_) => {
                    for (fd, key) in fds.iter().zip(keys) {
                        let revents = fd.revents();
                        if revents.is_empty() {
                            continue;
                        }
                        match key {
                            PollKey::Wake => {
                                if revents
                                    .intersects(PollFlags::IN | PollFlags::HUP | PollFlags::ERR)
                                {
                                    ready.wake = true;
                                }
                            }
                            PollKey::Signal => {
                                if revents
                                    .intersects(PollFlags::IN | PollFlags::HUP | PollFlags::ERR)
                                {
                                    ready.signal = true;
                                }
                            }
                            PollKey::Listener(index) => {
                                if revents
                                    .intersects(PollFlags::IN | PollFlags::HUP | PollFlags::ERR)
                                {
                                    ready.listeners.insert(index);
                                }
                            }
                            PollKey::Connection(id) => {
                                if revents
                                    .intersects(PollFlags::IN | PollFlags::HUP | PollFlags::ERR)
                                {
                                    ready.reads.insert(id);
                                }
                                if revents.intersects(PollFlags::HUP | PollFlags::ERR) {
                                    ready.broken.insert(id);
                                }
                            }
                        }
                    }
                }
                Err(error) if error == rustix::io::Errno::INTR => {}
                Err(error) => return Err(io_error(error)),
            }
        }

        if ready.signal && !stop.swap(true, Ordering::SeqCst) {
            signal_cause.store(true, Ordering::SeqCst);
        }
        if stop.load(Ordering::SeqCst) {
            let stop_now_ns = now_ns();
            server.backend_mut().begin_turn(stop_now_ns);
            graceful_stop(&mut server, &mut sockets);
            return Ok(if signal_cause.load(Ordering::SeqCst) {
                StopCause::Signal
            } else {
                StopCause::Internal
            });
        }

        if ready.wake {
            drain_wake(&descriptors.wake)?;
        }

        let now_ns = now_ns();
        if server.backend_mut().begin_turn(now_ns) {
            server.on_tick(now_ns);
        }

        accept_ready(
            &mut server,
            &mut listeners,
            &mut sockets,
            &ready.listeners,
            &mut skip_next,
            PeerRoots {
                proc: proc_root,
                cgroup: cgroup_root,
            },
            now_ns,
        );

        read_ready(
            &mut server,
            &mut sockets,
            &ready.reads,
            &mut read_buffer,
            now_ns,
        );

        let swept = server.poll(now_ns);
        drop_finished(&mut sockets, &swept);

        write_ready(&mut server, &mut sockets, now_ns);

        finish_broken(&mut server, &mut sockets, &ready.broken);
    }
}

#[cfg(test)]
mod tests {
    use std::io::{self, BufRead, BufReader, Read, Write};
    use std::net::Shutdown;
    use std::os::fd::OwnedFd;
    use std::os::linux::net::SocketAddrExt;
    use std::os::unix::net::{SocketAddr, UnixListener, UnixStream};
    use std::path::{Path, PathBuf};
    use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};
    use std::sync::mpsc::{sync_channel, Receiver, Sender, SyncSender};
    use std::sync::Arc;
    use std::thread::{self, JoinHandle};
    use std::time::{Duration, Instant};

    use hostobs_kernel::fs::MemFs;
    use hostobs_probe::hostfacts::{
        FactsAnswer, FactsConfig, HostFacts, HostFactsHandle, HostFactsWorker,
    };
    use hostobs_probe::live::ProbeBackend;
    use hostobs_probe::systemd::{Resolution, UnitResolver};
    use hostobs_proto::envelope::{check_end, check_evt, check_rep};
    use hostobs_proto::event::decode_event_frame;
    use hostobs_proto::frame::{decode_block, FrameHeader, FrameType};
    use rustix::event::{eventfd, EventfdFlags};

    use super::{
        cgroup_path_identity, parse_comm, peer_from_ucred, read_bounded, read_cgroup_key,
        read_cgroup_key_from, run, PollDescriptors, StopCause, MAX_CGROUP_BYTES,
    };
    use hostobs_serve::backend::{
        AnnotateArgs, AnnotateRefusal, AnnotateReply, Backend, BackendError, Caps, FixedBackend,
        Identity, StatusInfo, TickData, Turn,
    };
    use hostobs_serve::conn::{CgroupKey, Peer};
    use hostobs_serve::encode::{control_frame, server_prefix};
    use hostobs_serve::limits::Level;
    use hostobs_serve::query::QueryBackend;
    use hostobs_serve::selection::Selection;
    use hostobs_serve::server::{Server, ServerLimits};
    use hostobs_serve::tick::{query_block, BlockBounds};
    use hostobs_store::annotate::Annotator;
    use hostobs_store::events::EventKind;
    use hostobs_store::fsio::testdir::TempDir;
    use hostobs_store::store::{Store, StoreConfig};

    use crate::sampler::Published;

    const CLIENT_WAIT: Duration = Duration::from_secs(30);
    const HELLO_ARGS: &str = r#"{"client":"driver-test","proto":{"major":1,"minor":2}}"#;
    const CURRENT_ARGS: &str = r#"{"selection":{"entities":[{"inc":1}],"metrics":["m"]}}"#;

    static NEXT_SOCKET: AtomicU32 = AtomicU32::new(0);

    fn peer_fixture_root() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/peer-label")
    }

    fn raw_ucred(pid: i32, uid: u32) -> [u8; 12] {
        let mut bytes = [0_u8; 12];
        bytes[..4].copy_from_slice(&pid.to_ne_bytes());
        bytes[4..8].copy_from_slice(&uid.to_ne_bytes());
        bytes[8..12].copy_from_slice(&0_u32.to_ne_bytes());
        bytes
    }

    struct TestBackend {
        fixed: FixedBackend,
        seq: Arc<AtomicU64>,
        data: TickData,
        annotate_wake: OwnedFd,
        closed: Arc<AtomicU64>,
        stopped: Arc<AtomicU64>,
        block: Option<(Sender<()>, Receiver<()>)>,
        host_facts: Option<HostFactsHandle>,
    }

    impl TestBackend {
        fn new(
            seq: Arc<AtomicU64>,
            data: TickData,
            annotate_wake: OwnedFd,
            closed: Arc<AtomicU64>,
            stopped: Arc<AtomicU64>,
        ) -> TestBackend {
            let mut fixed = FixedBackend::new();
            fixed.identity.boot_id = String::from("00000000-0000-4000-8000-000000000009");
            TestBackend {
                fixed,
                seq,
                data,
                annotate_wake,
                closed,
                stopped,
                block: None,
                host_facts: None,
            }
        }

        fn with_host_facts(mut self, host_facts: HostFactsHandle) -> TestBackend {
            self.host_facts = Some(host_facts);
            self
        }

        fn blocking_once(mut self, entered: Sender<()>, release: Receiver<()>) -> TestBackend {
            self.block = Some((entered, release));
            self
        }
    }

    #[cfg(test)]
    hostobs_serve::unavailable_query_backend!(
        TestBackend,
        hostobs_serve::codes::Pool::Rows,
        hostobs_serve::codes::Pool::Procs
    );

    #[cfg(test)]
    impl Backend for TestBackend {
        fn identity(&self) -> Identity {
            self.fixed.identity()
        }

        fn caps(&self) -> Caps {
            // The explicit no-source query seam below is this backend's set.
            Caps::NONE
        }

        fn status(&self) -> StatusInfo {
            self.fixed.status()
        }

        fn current(&self, _selection: &Selection, max_rows: u32) -> Result<TickData, BackendError> {
            let limit = usize::try_from(max_rows).unwrap_or(usize::MAX);
            if self.data.rows.len() > limit {
                return Err(BackendError::TooManyRows);
            }
            let mut data = self.data.clone();
            data.header.seq = self.fixed.seen;
            Ok(data)
        }

        fn annotate(
            &mut self,
            _conn: hostobs_serve::hub::ConnId,
            _peer: &hostobs_serve::conn::Peer,
            args: &hostobs_serve::backend::AnnotateArgs,
        ) -> Result<hostobs_serve::backend::AnnotateReply, hostobs_serve::backend::AnnotateRefusal>
        {
            assert_eq!(args.kind, hostobs_serve::backend::AnnotateKind::Point);
            assert_eq!(args.name, "driver.window");
            self.seq.fetch_add(1, Ordering::SeqCst);
            rustix::io::write(&self.annotate_wake, &1u64.to_le_bytes())
                .expect("annotate wakes the server for the next turn");
            Ok(hostobs_serve::backend::AnnotateReply {
                t_mono_ns: 17,
                span: None,
            })
        }

        fn events(
            &mut self,
            args: &hostobs_serve::backend::EventsArgs,
        ) -> Result<hostobs_serve::backend::EventWindow, hostobs_serve::backend::PageRefusal>
        {
            self.fixed.events(args)
        }

        fn spans(
            &mut self,
            args: &hostobs_serve::backend::SpansArgs,
        ) -> Result<hostobs_serve::backend::SpanWindow, hostobs_serve::backend::PageRefusal>
        {
            self.fixed.spans(args)
        }

        fn resource_limits(
            &self,
            args: &hostobs_serve::resource_limits::LimitsArgs,
        ) -> Result<
            hostobs_serve::resource_limits::LimitsFacts,
            hostobs_serve::resource_limits::LimitsRefusal,
        > {
            let Some(host_facts) = &self.host_facts else {
                return Err(hostobs_serve::resource_limits::LimitsRefusal::Internal);
            };
            match host_facts.answer(&args.unit, self.fixed.seen) {
                FactsAnswer::Facts(facts) => Ok(facts.as_ref().clone()),
                FactsAnswer::Refused(refusal) => Err(refusal),
                FactsAnswer::Retry(state) => Err(state.refusal()),
            }
        }

        fn connection_closed(&mut self, conn: hostobs_serve::hub::ConnId) {
            self.closed.fetch_add(1, Ordering::SeqCst);
            self.fixed.connection_closed(conn);
        }

        fn stopped(&mut self) {
            // Recorded after every `connection_closed` of the stop path, so a test can tell the
            // one stop notice from a call somewhere in an ordinary turn.
            self.stopped.fetch_add(1, Ordering::SeqCst);
        }
    }

    impl Turn for TestBackend {
        fn begin_turn(&mut self, _now_ns: u64) -> bool {
            if let Some((entered, release)) = self.block.take() {
                entered.send(()).expect("test observes the blocked turn");
                release
                    .recv_timeout(CLIENT_WAIT)
                    .expect("test releases the blocked turn");
            }
            let seq = self.seq.load(Ordering::SeqCst);
            let fresh = seq != self.fixed.seen;
            self.fixed.seen = seq;
            fresh
        }
    }

    struct ProbeCloseBackend {
        inner: ProbeBackend,
        closed: OwnedFd,
    }

    #[cfg(test)]
    hostobs_serve::unavailable_query_backend!(
        ProbeCloseBackend,
        hostobs_serve::codes::Pool::Rows,
        hostobs_serve::codes::Pool::Procs
    );

    #[cfg(test)]
    impl Backend for ProbeCloseBackend {
        fn identity(&self) -> Identity {
            self.inner.identity()
        }

        fn caps(&self) -> Caps {
            self.inner.caps()
        }

        fn status(&self) -> StatusInfo {
            self.inner.status()
        }

        fn current(&self, selection: &Selection, max_rows: u32) -> Result<TickData, BackendError> {
            self.inner.current(selection, max_rows)
        }

        fn annotate(
            &mut self,
            conn: hostobs_serve::hub::ConnId,
            peer: &Peer,
            args: &AnnotateArgs,
        ) -> Result<AnnotateReply, AnnotateRefusal> {
            self.inner.annotate(conn, peer, args)
        }

        fn events(
            &mut self,
            args: &hostobs_serve::backend::EventsArgs,
        ) -> Result<hostobs_serve::backend::EventWindow, hostobs_serve::backend::PageRefusal>
        {
            self.inner.events(args)
        }

        fn spans(
            &mut self,
            args: &hostobs_serve::backend::SpansArgs,
        ) -> Result<hostobs_serve::backend::SpanWindow, hostobs_serve::backend::PageRefusal>
        {
            self.inner.spans(args)
        }

        fn connection_closed(&mut self, conn: hostobs_serve::hub::ConnId) {
            self.inner.connection_closed(conn);
            rustix::io::write(&self.closed, &1_u64.to_le_bytes())
                .expect("connection close signals the test");
        }

        fn stopped(&mut self) {
            self.inner.stopped();
        }
    }

    impl Turn for ProbeCloseBackend {
        fn begin_turn(&mut self, now_ns: u64) -> bool {
            self.inner.begin_turn(now_ns)
        }
    }

    struct Rig {
        addresses: Vec<(Level, SocketAddr)>,
        descriptors: PollDescriptors,
        stop: Arc<AtomicBool>,
        seq: Arc<AtomicU64>,
        now: Arc<AtomicU64>,
        closed: Arc<AtomicU64>,
        stopped: Arc<AtomicU64>,
        join: Option<JoinHandle<io::Result<StopCause>>>,
    }

    impl Rig {
        fn new(limits: ServerLimits, levels: &[Level], data: TickData) -> Rig {
            Self::with_backend(
                limits,
                levels,
                move |annotate_wake, seq, closed, stopped| {
                    TestBackend::new(seq, data, annotate_wake, closed, stopped)
                },
            )
        }

        fn with_backend<B>(
            limits: ServerLimits,
            levels: &[Level],
            build_backend: impl FnOnce(OwnedFd, Arc<AtomicU64>, Arc<AtomicU64>, Arc<AtomicU64>) -> B,
        ) -> Rig
        where
            B: Backend + Turn + QueryBackend + Send + 'static,
        {
            let wake =
                eventfd(0, EventfdFlags::CLOEXEC | EventfdFlags::NONBLOCK).expect("wake eventfd");
            let sampler_wake = wake.try_clone().expect("clone wake fd");
            let annotate_wake = wake.try_clone().expect("clone annotate wake fd");
            let signal =
                eventfd(0, EventfdFlags::CLOEXEC | EventfdFlags::NONBLOCK).expect("signal eventfd");
            let sampler_signal = signal.try_clone().expect("clone signal fd");
            let closed = Arc::new(AtomicU64::new(0));
            let stopped = Arc::new(AtomicU64::new(0));
            let stop = Arc::new(AtomicBool::new(false));
            let signal_cause = Arc::new(AtomicBool::new(false));
            let sampler_stop = Arc::clone(&stop);
            let sampler_signal_cause = Arc::clone(&signal_cause);
            let seq = Arc::new(AtomicU64::new(0));
            let now = Arc::new(AtomicU64::new(1));
            let thread_now = Arc::clone(&now);

            let mut listeners = Vec::with_capacity(levels.len());
            let mut addresses = Vec::with_capacity(levels.len());
            for level in levels {
                let serial = NEXT_SOCKET.fetch_add(1, Ordering::Relaxed);
                let name = format!(
                    "hostobs-driver-{}-{}-{serial}",
                    std::process::id(),
                    level.name()
                );
                let address =
                    SocketAddr::from_abstract_name(name.as_bytes()).expect("abstract address");
                let listener = UnixListener::bind_addr(&address).expect("abstract listener");
                listener
                    .set_nonblocking(true)
                    .expect("non-blocking listener");
                addresses.push((*level, address));
                listeners.push((*level, listener));
            }

            let backend = build_backend(
                annotate_wake,
                Arc::clone(&seq),
                Arc::clone(&closed),
                Arc::clone(&stopped),
            );
            let server = Server::new(limits, backend);
            let proc_root = peer_fixture_root().join("proc");
            let cgroup_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                .join("../../crates/kernel/tests/fixtures/cgroupfs");
            let join = thread::spawn(move || {
                let mut clock = move || thread_now.load(Ordering::SeqCst);
                run(
                    server,
                    listeners,
                    PollDescriptors {
                        wake,
                        signal: sampler_signal,
                    },
                    sampler_stop,
                    sampler_signal_cause,
                    &proc_root,
                    &cgroup_root,
                    &mut clock,
                )
            });

            Rig {
                addresses,
                descriptors: PollDescriptors {
                    wake: sampler_wake,
                    signal,
                },
                stop,
                seq,
                now,
                closed,
                stopped,
                join: Some(join),
            }
        }

        fn connect(&self, level: Level) -> Client {
            let address = self
                .addresses
                .iter()
                .find_map(|(held, address)| (*held == level).then_some(address))
                .expect("configured level");
            let stream = UnixStream::connect_addr(address).expect("connect to driver");
            stream
                .set_read_timeout(Some(CLIENT_WAIT))
                .expect("read timeout");
            stream
                .set_write_timeout(Some(CLIENT_WAIT))
                .expect("write timeout");
            Client { stream }
        }

        fn connect_json(&self, level: Level) -> JsonClient {
            let address = self
                .addresses
                .iter()
                .find_map(|(held, address)| (*held == level).then_some(address))
                .expect("configured level");
            let stream = UnixStream::connect_addr(address).expect("connect JSON client");
            stream
                .set_read_timeout(Some(CLIENT_WAIT))
                .expect("read timeout");
            stream
                .set_write_timeout(Some(CLIENT_WAIT))
                .expect("write timeout");
            JsonClient {
                reader: BufReader::new(stream),
            }
        }

        fn tick(&self) {
            let next = self.seq.fetch_add(1, Ordering::SeqCst).saturating_add(1);
            assert_eq!(self.seq.load(Ordering::SeqCst), next);
            self.now.fetch_add(1_000, Ordering::SeqCst);
            rustix::io::write(&self.descriptors.wake, &1u64.to_le_bytes()).expect("wake eventfd");
        }

        fn stop_and_join(&mut self) -> io::Result<()> {
            if let Some(join) = self.join.take() {
                self.stop.store(true, Ordering::SeqCst);
                rustix::io::write(&self.descriptors.wake, &1u64.to_le_bytes()).expect("stop wake");
                let cause = join.join().expect("driver thread does not panic")?;
                assert_eq!(
                    cause,
                    StopCause::Internal,
                    "internal stop is reported as not signal-triggered"
                );
                Ok(())
            } else {
                Ok(())
            }
        }
    }

    impl Drop for Rig {
        fn drop(&mut self) {
            if let Some(join) = self.join.take() {
                self.stop.store(true, Ordering::SeqCst);
                let _ = rustix::io::write(&self.descriptors.wake, &1u64.to_le_bytes());
                let _ = join.join();
            }
        }
    }

    struct Client {
        stream: UnixStream,
    }

    struct JsonClient {
        reader: BufReader<UnixStream>,
    }

    impl JsonClient {
        fn request(&mut self, body: &str) -> String {
            let stream = self.reader.get_mut();
            stream
                .write_all(body.as_bytes())
                .expect("write JSON request");
            stream.write_all(b"\n").expect("write JSON newline");
            let mut line = String::new();
            self.reader
                .read_line(&mut line)
                .expect("read JSON reply line");
            line
        }
    }

    fn request_frame(corr: u32, verb: &str, args: &str) -> Vec<u8> {
        let body = format!(r#"{{"verb":"{verb}","args":{args}}}"#);
        control_frame(FrameType::Req, corr, body.as_bytes())
    }

    impl Client {
        fn send_request(&mut self, corr: u32, verb: &str, args: &str) {
            let frame = request_frame(corr, verb, args);
            self.stream.write_all(&frame).expect("write request");
        }

        fn read_prefix(&mut self) {
            let mut prefix = [0u8; 8];
            self.stream.read_exact(&mut prefix).expect("server prefix");
            assert_eq!(prefix, server_prefix(1, 2));
        }

        fn frame(&mut self) -> Option<Vec<u8>> {
            let mut header = [0u8; 12];
            match self.stream.read_exact(&mut header) {
                Ok(()) => {}
                Err(error)
                    if matches!(
                        error.kind(),
                        io::ErrorKind::UnexpectedEof
                            | io::ErrorKind::ConnectionReset
                            | io::ErrorKind::ConnectionAborted
                    ) =>
                {
                    return None;
                }
                Err(error) => panic!("read frame header: {error}"),
            }
            let len = u32::from_le_bytes([header[0], header[1], header[2], header[3]]);
            let len = usize::try_from(len).expect("frame length");
            assert!(len >= header.len(), "frame length {len} below header");
            let mut frame = vec![0u8; len];
            frame[..header.len()].copy_from_slice(&header);
            self.stream
                .read_exact(&mut frame[header.len()..])
                .expect("frame body");
            Some(frame)
        }

        fn hello(&mut self) -> String {
            self.stream
                .write_all(&server_prefix(1, 2))
                .expect("client prefix");
            self.send_request(1, "hello", HELLO_ARGS);
            self.read_prefix();
            let frame = self.frame().expect("hello REP");
            assert_frame(&frame, FrameType::Rep, 1);
            let payload = payload(&frame);
            let rep = check_rep(payload, false).expect("hello REP envelope");
            assert!(rep.ok);
            String::from_utf8(payload.to_vec()).expect("UTF-8 payload")
        }

        fn current(&mut self, corr: u32) {
            self.send_request(corr, "current", CURRENT_ARGS);
            let rep = self.frame().expect("current REP");
            assert_frame(&rep, FrameType::Rep, corr);
            let body = payload(&rep);
            assert!(check_rep(body, false).expect("current REP envelope").ok);

            let block = self.frame().expect("current BLOCK");
            assert_frame(&block, FrameType::Block, corr);
            let decoded = decode_block(&block).expect("current block");
            assert_eq!(decoded.corr, corr);

            let end = self.frame().expect("current END");
            assert_frame(&end, FrameType::End, corr);
            assert_eq!(
                end_reason(&end),
                (true, 1, 0, Some(String::from("complete")))
            );
        }

        fn subscribe(&mut self, corr: u32, args: &str) {
            self.send_request(corr, "subscribe", args);
            let rep = self.frame().expect("subscribe REP");
            assert_frame(&rep, FrameType::Rep, corr);
            assert!(
                check_rep(payload(&rep), false)
                    .expect("subscribe envelope")
                    .ok
            );
        }

        fn block_seq(&mut self, corr: u32) -> u64 {
            let frame = self.frame().expect("live BLOCK");
            assert_frame(&frame, FrameType::Block, corr);
            decode_block(&frame).expect("live block").header.seq
        }

        fn expect_clean_eof(&mut self) {
            assert!(
                self.frame().is_none(),
                "connection must end after the final frame"
            );
        }
    }

    fn payload(frame: &[u8]) -> &[u8] {
        frame.get(12..).expect("frame payload")
    }

    fn assert_frame(frame: &[u8], kind: FrameType, corr: u32) {
        let header = FrameHeader::parse(frame).expect("frame header");
        assert_eq!(header.frame_type, kind, "frame type");
        assert_eq!(header.corr, corr, "frame correlation");
    }

    fn end_reason(frame: &[u8]) -> (bool, u32, u32, Option<String>) {
        let body = payload(frame);
        let end = check_end(body).expect("END envelope");
        let reason = end.reason.map(|range| {
            String::from_utf8(body.get(range).expect("reason range").to_vec())
                .expect("UTF-8 reason")
        });
        (end.ok, end.blocks, end.dropped, reason)
    }

    fn selection_args(metrics: &[String]) -> String {
        let metrics = metrics
            .iter()
            .map(|name| format!("\"{name}\""))
            .collect::<Vec<_>>()
            .join(",");
        format!(
            r#"{{"selection":{{"entities":[{{"all":true}}],"metrics":[{metrics}]}},"interval_ms":1000}}"#
        )
    }

    fn small_data() -> TickData {
        TickData::example(0, &[1], &["m"])
    }

    fn wait_for_served(rig: &Rig, level: Level) -> Client {
        let deadline = Instant::now() + CLIENT_WAIT;
        loop {
            let mut client = rig.connect(level);
            let wrote = client
                .stream
                .write_all(&server_prefix(1, 2))
                .and_then(|()| {
                    client
                        .stream
                        .write_all(&request_frame(1, "hello", HELLO_ARGS))
                })
                .is_ok();
            if wrote {
                let mut prefix = [0u8; 8];
                if client.stream.read_exact(&mut prefix).is_ok() {
                    assert_eq!(prefix, server_prefix(1, 2));
                    let frame = client.frame().expect("retried hello REP");
                    assert_frame(&frame, FrameType::Rep, 1);
                    return client;
                }
            }
            assert!(
                Instant::now() < deadline,
                "the previous connection was never released"
            );
            thread::sleep(Duration::from_millis(5));
        }
    }

    #[test]
    fn hello_names_the_level_and_announces_the_configured_limits() {
        let mut limits = ServerLimits::new();
        limits.probe.tick_ms = 250;
        limits.probe.max_rows = 7;
        let rig = Rig::new(limits, &[Level::Observe, Level::Operator], small_data());

        let mut observe = rig.connect(Level::Observe);
        let observe_hello = observe.hello();
        assert!(observe_hello.contains(r#""level":"observe""#));
        assert!(observe_hello.contains(r#""tick_ms":250"#));
        assert!(observe_hello.contains(r#""max_rows":7"#));

        let mut operator = rig.connect(Level::Operator);
        let operator_hello = operator.hello();
        assert!(operator_hello.contains(r#""level":"operator""#));
        assert!(operator_hello.contains(r#""tick_ms":250"#));
        assert!(operator_hello.contains(r#""max_rows":7"#));
    }

    #[test]
    fn current_is_a_rep_then_one_block_then_a_complete_end() {
        let rig = Rig::new(ServerLimits::new(), &[Level::Observe], small_data());
        let mut client = rig.connect(Level::Observe);
        client.hello();
        client.current(2);
    }

    #[test]
    fn subscribed_clients_receive_each_bumped_tick_in_increasing_sequence() {
        let mut limits = ServerLimits::new();
        limits.probe.tick_ms = 1_000;
        let rig = Rig::new(limits, &[Level::Observe], small_data());
        let mut client = rig.connect(Level::Observe);
        client.hello();
        client.subscribe(2, &selection_args(&[String::from("m")]));

        rig.tick();
        assert_eq!(client.block_seq(2), 1);
        rig.tick();
        assert_eq!(client.block_seq(2), 2);
    }

    #[test]
    fn an_annotate_tick_published_during_a_request_reaches_subscribers_next_turn() {
        let mut limits = ServerLimits::new();
        limits.probe.tick_ms = 1_000;
        let rig = Rig::new(limits, &[Level::Observe, Level::Observer], small_data());
        let mut subscriber = rig.connect(Level::Observe);
        subscriber.hello();
        subscriber.subscribe(2, &selection_args(&[String::from("m")]));
        rig.tick();
        assert_eq!(subscriber.block_seq(2), 1);

        let mut emitter = rig.connect_json(Level::Observer);
        let reply = emitter.request(
            r#"{"corr":1,"verb":"annotate","args":{"kind":"point","name":"driver.window","key":null,"ctx":{},"outcome":null,"code":null,"attrs":{}}}"#,
        );
        assert!(reply.contains(r#""ok":true"#), "{reply}");
        assert!(reply.contains(r#""t_mono_ns":17"#), "{reply}");
        assert_eq!(subscriber.block_seq(2), 2);
    }

    struct BlockingResolver {
        entered: std::sync::Mutex<SyncSender<()>>,
        release: std::sync::Mutex<Receiver<()>>,
    }

    impl UnitResolver for BlockingResolver {
        fn show(
            &self,
            _unit: &str,
        ) -> Result<Resolution, hostobs_serve::resource_limits::LimitsRefusal> {
            self.entered
                .lock()
                .expect("entered")
                .send(())
                .expect("test observes acquisition");
            self.release
                .lock()
                .expect("release")
                .recv_timeout(CLIENT_WAIT)
                .expect("test releases acquisition");
            Ok(Resolution {
                load_state: Some(String::from("loaded")),
                fragment_path: Some(String::from("/usr/lib/systemd/system/foo.service")),
                control_group: Some(String::from("/system.slice/foo.service")),
            })
        }
    }

    #[test]
    fn a_blocked_acquisition_leaves_a_second_socket_and_telemetry_served() {
        let mut limits = ServerLimits::new();
        limits.probe.tick_ms = 1_000;
        let (entered_tx, entered_rx) = sync_channel(1);
        let (release_tx, release_rx) = sync_channel(1);
        let sources = HostFacts {
            resolver: Box::new(BlockingResolver {
                entered: std::sync::Mutex::new(entered_tx),
                release: std::sync::Mutex::new(release_rx),
            }),
            fs: Box::new(MemFs::new()),
            authored_fragment_roots: vec![PathBuf::from("/usr/lib/systemd/system")],
        };
        let facts_config = FactsConfig {
            max_age_ns: 5_000_000_000,
            max_entries: 4,
            max_bytes: 65_536,
            reply_max_bytes: 16_384,
        };
        let (host_facts, worker) =
            HostFactsWorker::spawn(sources, facts_config, Arc::new(|| 1_u64))
                .expect("acquisition worker");
        let mut rig = Rig::with_backend(
            limits,
            &[Level::Observer, Level::Observe],
            move |annotate_wake, seq, closed, stopped| {
                TestBackend::new(seq, small_data(), annotate_wake, closed, stopped)
                    .with_host_facts(host_facts)
            },
        );

        // The first request is answered in its own turn with the typed cold state; the
        // worker then blocks inside `systemctl show` until this test releases it.
        let mut observer = rig.connect_json(Level::Observer);
        let hello = format!("{{\"corr\":1,\"verb\":\"hello\",\"args\":{HELLO_ARGS}}}");
        assert!(observer.request(&hello).contains(r#""ok":true"#));
        let reply = observer
            .request(r#"{"corr":2,"verb":"resource-limits","args":{"unit":"foo.service"}}"#);
        assert!(reply.contains(r#""code":"facts-cold""#), "{reply}");
        entered_rx
            .recv_timeout(CLIENT_WAIT)
            .expect("the worker is inside acquisition");

        // A second socket still gets a normal reply and a telemetry tick while the child is
        // held: no sleep, the handshake above is the whole synchronisation.
        let mut observe = rig.connect(Level::Observe);
        observe.hello();
        observe.current(2);
        observe.subscribe(3, &selection_args(&[String::from("m")]));
        rig.tick();
        assert_eq!(observe.block_seq(3), 1);

        release_tx.send(()).expect("release the held acquisition");
        worker.shutdown();
        rig.stop_and_join().expect("driver stops cleanly");
    }

    #[test]
    fn observer_eof_after_idle_window_stores_the_inferred_end_at_close_time() {
        let temp = TempDir::new("driver-span-close");
        let mut store_config = StoreConfig::plan_v4(temp.path(), 4242, 1).expect("store config");
        for tier in &mut store_config.tiers {
            tier.require_tmpfs = false;
        }
        let store = Store::open(store_config.clone()).expect("store");
        let fixed = FixedBackend::new();
        let started_mono_ns = 1;
        let started_real_ns = 1_000;
        let probe = ProbeBackend::new(
            fixed.identity(),
            Arc::new(Published::new(started_mono_ns, started_real_ns)),
            store,
            Annotator::new(50, 64).expect("annotator"),
            HostFactsHandle::refusing(),
            Caps::NONE,
            || 0,
        );
        let close_signal = eventfd(0, EventfdFlags::CLOEXEC).expect("close eventfd");
        let backend_signal = close_signal.try_clone().expect("clone close eventfd");
        let mut rig = Rig::with_backend(
            ServerLimits::new(),
            &[Level::Observer],
            move |_annotate_wake, _seq, _closed, _stopped| ProbeCloseBackend {
                inner: probe,
                closed: backend_signal,
            },
        );

        let mut client = rig.connect_json(Level::Observer);
        let hello = format!("{{\"corr\":1,\"verb\":\"hello\",\"args\":{HELLO_ARGS}}}");
        assert!(client.request(&hello).contains(r#""ok":true"#));
        let begin = concat!(
            r#"{"corr":2,"verb":"annotate","args":{"kind":"begin","name":"run","#,
            r#""key":null,"ctx":{},"outcome":null,"code":null,"attrs":{}}}"#,
        );
        assert!(client.request(begin).contains(r#""span":1"#));

        let close_ns = 400_000_000_001_u64;
        assert!(close_ns > 300_000_000_000, "close is beyond idle_ms");
        rig.now.store(close_ns, Ordering::SeqCst);
        drop(client);
        let mut signal = [0_u8; 8];
        assert_eq!(
            rustix::io::read(&close_signal, &mut signal).expect("peer EOF closes the span"),
            signal.len()
        );
        rig.stop_and_join().expect("driver stops cleanly");

        let expected_real_ns = started_real_ns
            .checked_add(i64::try_from(close_ns - started_mono_ns).expect("elapsed fits"))
            .expect("real time fits");
        let store = Store::open(store_config).expect("reopen store");
        let disk = store
            .events()
            .range(0, i64::MAX, 8, 1 << 16)
            .expect("read event records");
        assert_eq!(disk.len(), 2, "begin and inferred end are on disk");
        let ends: Vec<_> = disk
            .records
            .iter()
            .filter_map(|record| {
                decode_event_frame(&record.payload)
                    .ok()
                    .filter(|payload| payload.kind == EventKind::End.code())
                    .map(|payload| (record.real_ns, payload))
            })
            .collect();
        assert_eq!(ends.len(), 1);
        let (real_ns, payload) = &ends[0];
        assert_eq!(*real_ns, expected_real_ns);
        assert_eq!(
            payload.t_mono_ns,
            i64::try_from(close_ns).expect("monotonic time fits")
        );
        assert_eq!(payload.span, 1);
        assert!(payload.inferred);
    }

    #[test]
    fn internal_shutdown_finishes_a_live_connection_once() {
        let mut rig = Rig::new(ServerLimits::new(), &[Level::Observer], small_data());
        let mut client = rig.connect(Level::Observer);
        client.hello();

        rig.stop_and_join().expect("internal shutdown succeeds");
        assert_eq!(rig.closed.load(Ordering::SeqCst), 1);
        assert_eq!(
            rig.stopped.load(Ordering::SeqCst),
            1,
            "the internal stop path hands the backend one stop notice"
        );
    }

    #[test]
    fn signal_eventfd_triggers_internal_shutdown_and_reports_signal_stop() {
        let mut rig = Rig::new(ServerLimits::new(), &[Level::Observer], small_data());
        let mut client = rig.connect(Level::Observer);
        client.hello();

        rustix::io::write(&rig.descriptors.signal, &1u64.to_le_bytes())
            .expect("write signal eventfd");
        let cause = rig
            .join
            .take()
            .expect("driver thread is running")
            .join()
            .expect("driver thread does not panic")
            .expect("signal shutdown succeeds");
        assert_eq!(
            cause,
            StopCause::Signal,
            "signal descriptor caused the stop"
        );
        // The internal path closes every connection with the `closing` EVT (`shutting-down`), the
        // same shape `stop_closes_every_client_with_shutting_down_then_returns` asserts. An END
        // would be a different wire event and would claim the stream completed.
        let closing = client
            .frame()
            .expect("signal shutdown sends the closing EVT");
        assert_frame(&closing, FrameType::Evt, 0);
        let body = payload(&closing);
        check_evt(body).expect("closing event");
        assert_eq!(
            String::from_utf8(body.to_vec()).expect("UTF-8 closing"),
            r#"{"event":"closing","reason":"shutting-down"}"#
        );
        client.expect_clean_eof();
        assert_eq!(rig.closed.load(Ordering::SeqCst), 1);
        assert_eq!(
            rig.stopped.load(Ordering::SeqCst),
            1,
            "the signal stop path hands the backend one stop notice"
        );
    }

    #[test]
    fn a_queued_signal_does_not_override_a_sampler_stop() {
        // The sampler's guard sets the stop flag first, then a SIGTERM is queued. The signal
        // descriptor is readable when the loop observes the stop, so returning its readiness
        // would call this graceful and exit 0; the recorded cause is what decides.
        let (entered_tx, entered_rx) = std::sync::mpsc::channel();
        let (release_tx, release_rx) = std::sync::mpsc::channel();
        let mut rig = Rig::with_backend(
            ServerLimits::new(),
            &[Level::Observer],
            move |annotate_wake, seq, closed, stopped| {
                TestBackend::new(seq, small_data(), annotate_wake, closed, stopped)
                    .blocking_once(entered_tx, release_rx)
            },
        );
        rig.tick();
        entered_rx
            .recv_timeout(CLIENT_WAIT)
            .expect("backend reaches the blocked turn after its stop check");
        rig.stop.store(true, Ordering::SeqCst);
        rustix::io::write(&rig.descriptors.signal, &1u64.to_le_bytes())
            .expect("write signal eventfd");
        release_tx.send(()).expect("release the blocked turn");
        let cause = rig
            .join
            .take()
            .expect("driver thread is running")
            .join()
            .expect("driver thread does not panic")
            .expect("queued-signal shutdown succeeds");
        assert_eq!(
            cause,
            StopCause::Internal,
            "the queued signal is readable, but the sampler stop was recorded first"
        );
    }

    #[test]
    fn peer_credentials_enforce_the_per_uid_connection_cap() {
        // A consistent per-peer uid reaches the per-uid cap; neither uid nor pid values are
        // client-visible, so a pid-path mutant may legitimately survive assay.
        let mut limits = ServerLimits::new();
        limits.observe.max_connections_per_uid = 1;
        let rig = Rig::new(limits, &[Level::Observe], small_data());

        let mut first = rig.connect(Level::Observe);
        first.hello();
        let mut second = rig.connect(Level::Observe);
        let mut byte = [0u8; 1];
        match second.stream.read(&mut byte) {
            Ok(0) => {}
            Err(error)
                if matches!(
                    error.kind(),
                    io::ErrorKind::ConnectionReset | io::ErrorKind::ConnectionAborted
                ) => {}
            Ok(count) => panic!("refused connection sent {count} bytes"),
            Err(error) => panic!("refused connection read: {error}"),
        }

        first.current(2);
    }

    #[test]
    fn a_slow_reader_is_shed_while_another_subscriber_keeps_receiving() {
        let mut limits = ServerLimits::new();
        limits.probe.tick_ms = 1_000;
        limits.probe.max_rows = 1_024;
        limits.observe.stall_ms = 3_600_000;
        limits.observe.frame_completion_ms = 3_600_000;
        let incs: Vec<u64> = (0..1_024).collect();
        let metrics: Vec<String> = (0..64).map(|index| format!("m{index:02}")).collect();
        let data = TickData::example(
            0,
            &incs,
            &metrics.iter().map(String::as_str).collect::<Vec<_>>(),
        );
        let block_len = query_block(
            data.clone(),
            BlockBounds {
                max_rows: limits.probe.max_rows,
                max_block_bytes: limits.probe.max_block_bytes,
            },
        )
        .expect("test block fits the default bound")
        .len();
        let block_len = u32::try_from(block_len).expect("test block length");
        limits.probe.client_queue_bytes = block_len;
        limits.probe.query_queue_bytes = block_len;
        limits.probe.max_block_bytes = block_len;
        let rig = Rig::new(limits, &[Level::Observe], data);

        let mut slow = rig.connect(Level::Observe);
        slow.hello();
        slow.subscribe(2, &selection_args(&metrics));
        let mut fast = rig.connect(Level::Observe);
        fast.hello();
        fast.subscribe(2, &selection_args(&metrics));

        let mut later_dropped = None;
        for expected in 1..=48u64 {
            rig.tick();
            assert_eq!(fast.block_seq(2), expected);
        }

        for _ in 0..96 {
            let frame = slow.frame().expect("slow client stream");
            let header = FrameHeader::parse(&frame).expect("slow frame header");
            match header.frame_type {
                FrameType::Block => {
                    assert_eq!(header.corr, 2);
                    let block = decode_block(&frame).expect("slow block");
                    if block.header.dropped > 0 {
                        later_dropped = Some(block.header.dropped);
                        break;
                    }
                    rig.tick();
                }
                other => panic!(
                    "unexpected slow-reader frame {other:?}; WIRE section 5.3 must count drops"
                ),
            }
        }
        assert!(
            later_dropped.is_some_and(|dropped| dropped > 0),
            "the next pinned block must show dropped > 0"
        );
    }

    #[test]
    fn half_close_gets_client_eof_and_a_finished_client_makes_room() {
        let mut limits = ServerLimits::new();
        limits.probe.tick_ms = 1_000;
        limits.observe.max_connections = 1;
        let rig = Rig::new(limits, &[Level::Observe], small_data());

        let mut client = rig.connect(Level::Observe);
        client.hello();
        client.subscribe(2, &selection_args(&[String::from("m")]));
        client
            .stream
            .shutdown(Shutdown::Write)
            .expect("client half-close");
        let end = client.frame().expect("client-eof END");
        assert_frame(&end, FrameType::End, 2);
        assert_eq!(
            end_reason(&end),
            (true, 0, 0, Some(String::from("client-eof")))
        );
        client.expect_clean_eof();

        let disconnected = rig.connect(Level::Observe);
        drop(disconnected);
        let mut replacement = wait_for_served(&rig, Level::Observe);
        replacement.current(3);
    }

    #[test]
    fn pid_zero_is_invisible_without_constructing_a_rustix_pid() {
        let fixture = peer_fixture_root();
        let credentials = raw_ucred(0, 1000);
        let peer = peer_from_ucred(
            &credentials,
            credentials.len(),
            &fixture.join("proc"),
            &fixture.join("proc"),
        )
        .expect("pid zero still has valid credentials");
        assert_eq!(peer.uid, 1000);
        assert_eq!(peer.pid, None);
        assert_eq!(peer.comm, None);
        assert_eq!(peer.cgroup, None);
    }

    #[test]
    fn positive_pid_is_visible() {
        let fixture = peer_fixture_root();
        let credentials = raw_ucred(42, 1000);
        let peer = peer_from_ucred(
            &credentials,
            credentials.len(),
            &fixture.join("proc"),
            &fixture.join("proc"),
        )
        .expect("pid 42 credentials");
        assert_eq!(peer.pid, Some(42));
        assert_eq!(peer.comm, Some(String::from("probe")));
        assert_eq!(parse_comm(b"probe\n"), Some(String::from("probe")));
    }

    #[test]
    fn read_bounded_refuses_content_over_limit() {
        let fixture = peer_fixture_root();
        assert_eq!(read_bounded(&fixture.join("proc/42/comm"), 5), None);
        assert_eq!(read_bounded(&fixture.join("proc/18/cgroup"), 8), None);
    }

    #[test]
    fn truncated_and_negative_peer_credentials_are_refused() {
        let fixture = peer_fixture_root();
        let credentials = raw_ucred(42, 1000);
        assert!(peer_from_ucred(
            &credentials,
            8,
            &fixture.join("proc"),
            &fixture.join("proc"),
        )
        .is_none());

        let credentials = raw_ucred(-1, 1000);
        assert!(peer_from_ucred(
            &credentials,
            credentials.len(),
            &fixture.join("proc"),
            &fixture.join("proc"),
        )
        .is_none());
    }

    #[test]
    fn gone_peer_has_no_comm() {
        let fixture = peer_fixture_root();
        // The fixture proc tree has no entry for pid 43: the peer has gone.
        let credentials = raw_ucred(43, 1000);
        let peer = peer_from_ucred(
            &credentials,
            credentials.len(),
            &fixture.join("proc"),
            &fixture.join("proc"),
        )
        .expect("pid 43 credentials");
        assert_eq!(peer.comm, None);
    }

    #[test]
    fn non_utf8_comm_is_omitted() {
        assert_eq!(parse_comm(&[0xff, b'\n']), None);
    }

    #[test]
    fn control_character_comm_is_omitted_but_non_ascii_utf8_is_kept() {
        assert_eq!(parse_comm(b"\x1b]0;x\x07\n"), None);
        assert_eq!(parse_comm(b"a\nb"), None);
        assert_eq!(parse_comm("café\n".as_bytes()), Some(String::from("café")));
    }

    #[test]
    fn parent_component_in_peer_cgroup_path_is_omitted() {
        let fixture = peer_fixture_root().join("proc/17/cgroup");
        let key = read_cgroup_key(&fixture, Path::new("unused-root"), |_| {
            panic!("invalid cgroup path must be rejected before stat")
        });
        assert_eq!(key, None);
    }

    #[test]
    fn peer_cgroup_depth_is_capped_before_identity_lookup() {
        let root = Path::new("fixture-cgroup-root");
        let sixty_four = format!("0::/{}", vec!["x"; 64].join("/"));
        let mut identity_calls = 0;
        let key = read_cgroup_key_from(sixty_four.as_bytes(), root, |_| {
            identity_calls += 1;
            Ok((10, 23, true))
        });
        assert_eq!(key, Some(CgroupKey { dev: 10, inode: 23 }));
        assert_eq!(identity_calls, 65, "root plus 64 membership components");

        let sixty_five = format!("0::/{}", vec!["x"; 65].join("/"));
        identity_calls = 0;
        let key = read_cgroup_key_from(sixty_five.as_bytes(), root, |_| {
            identity_calls += 1;
            Ok((10, 23, true))
        });
        assert_eq!(key, None);
        assert_eq!(
            identity_calls, 0,
            "over-depth paths are refused before stat"
        );
    }

    #[test]
    fn peer_cgroup_read_accepts_four_kibibytes_and_refuses_more() {
        let mut components = Vec::new();
        for index in 0..64 {
            components.push("x".repeat(if index < 3 { 62 } else { 63 }));
        }
        let contents = format!("0::/{}", components.join("/"));
        assert_eq!(contents.len(), MAX_CGROUP_BYTES);

        let root = Path::new("fixture-cgroup-root");
        let mut identity_calls = 0;
        let key = read_cgroup_key_from(contents.as_bytes(), root, |_| {
            identity_calls += 1;
            Ok((10, 23, true))
        });
        assert_eq!(key, Some(CgroupKey { dev: 10, inode: 23 }));
        assert_eq!(identity_calls, 65);

        let too_long = format!("{contents}x");
        identity_calls = 0;
        let key = read_cgroup_key_from(too_long.as_bytes(), root, |_| {
            identity_calls += 1;
            Ok((10, 23, true))
        });
        assert_eq!(key, None);
        assert_eq!(identity_calls, 0, "oversized reads are refused before stat");
    }

    #[test]
    fn peer_cgroup_on_a_different_device_is_omitted() {
        let fixture = peer_fixture_root().join("proc/18/cgroup");
        let root = Path::new("fixture-cgroup-root");
        let key = read_cgroup_key(&fixture, root, |path| {
            if path == root {
                Ok((10, 1, true))
            } else {
                assert_eq!(path, root.join("child"));
                Ok((11, 2, true))
            }
        });
        assert_eq!(key, None);

        let key = read_cgroup_key(&fixture, root, |path| {
            if path == root {
                Ok((10, 1, true))
            } else {
                assert_eq!(path, root.join("child"));
                Ok((10, 23, true))
            }
        });
        assert_eq!(key, Some(CgroupKey { dev: 10, inode: 23 }));
    }

    #[test]
    fn zero_peer_cgroup_device_or_inode_is_omitted() {
        let fixture = peer_fixture_root().join("proc/18/cgroup");
        let root = Path::new("fixture-cgroup-root");

        for target_identity in [(0, 23, true), (10, 0, true)] {
            // The root shares the target's device, so only the zero checks can refuse the label.
            let key = read_cgroup_key(&fixture, root, |path| {
                if path == root {
                    Ok((target_identity.0, 1, true))
                } else {
                    assert_eq!(path, root.join("child"));
                    Ok(target_identity)
                }
            });
            assert_eq!(key, None);
        }
    }

    #[test]
    fn symlinked_or_non_directory_peer_cgroup_path_is_omitted() {
        // Committed trees: writes are not allowed in this crate, test code included.
        let paths = peer_fixture_root().join("cgroup-paths");
        let nested = paths.join("grandchild.cgroup");

        // Positive control: the same membership resolves where `child` is a real directory.
        assert!(read_cgroup_key(&nested, &paths.join("directory"), cgroup_path_identity).is_some());

        let linked = paths.join("linked");
        // The committed link must still be a link to a real tree, or the refusal proves nothing.
        assert!(linked.join("child").is_symlink());
        assert!(linked.join("child/grandchild").is_dir());
        assert_eq!(
            read_cgroup_key(&nested, &linked, cgroup_path_identity),
            None
        );

        let file = paths.join("file");
        assert!(file.join("child").is_file());
        assert_eq!(
            read_cgroup_key(&paths.join("child.cgroup"), &file, cgroup_path_identity),
            None
        );
    }

    #[test]
    fn stop_closes_every_client_with_shutting_down_then_returns() {
        let mut rig = Rig::new(ServerLimits::new(), &[Level::Observe], small_data());
        let mut client = rig.connect(Level::Observe);
        client.hello();
        client.subscribe(2, &selection_args(&[String::from("m")]));

        rig.stop_and_join().expect("driver stop");
        let closing = client.frame().expect("closing EVT");
        assert_frame(&closing, FrameType::Evt, 0);
        let body = payload(&closing);
        check_evt(body).expect("closing event");
        assert_eq!(
            String::from_utf8(body.to_vec()).expect("UTF-8 closing"),
            r#"{"event":"closing","reason":"shutting-down"}"#
        );
        client.expect_clean_eof();
    }
}
