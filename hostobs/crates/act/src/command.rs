//! The probe's one child-process boundary.
//!
//! `tools/check-lints.py` refuses `Command::new` outside this package and
//! `crates/store/src/fsio.rs`: starting a child is a capability the plan confines to the
//! side-effect boundary. The single child hostobs starts — systemd's own `systemctl show`,
//! for `resource-limits/1` — is therefore started here and nowhere else.

use std::io::Read;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::time::{Duration, Instant};

use rustix::event::{PollFd, PollFlags, Timespec};
use rustix::io::Errno;

/// One child's answer: whether it exited successfully, and its bounded standard output.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Answer {
    /// Whether the child exited successfully.
    pub success: bool,
    /// The child's standard output, at most `max_stdout` bytes.
    pub stdout: Vec<u8>,
}

/// Run one child and return its bounded answer, or `None` when it cannot be had.
///
/// `deadline` bounds **the whole exchange**, not only the wait for the exit: the loop that
/// polls the child, the stdout read and the reap all run inside the same [`Instant`]. A child
/// that outlives the deadline is killed and reaped ([`abandon`]), and a child that exited but
/// left a descendant holding its stdout open is abandoned at the same deadline instead of
/// blocking the caller on a read that never reaches end-of-file: every stdout read is issued
/// only after a readiness poll inside the deadline. `None` is every way the answer
/// is *not* established: the program cannot be started, the deadline passes, polling or
/// reading the pipe fails, waiting fails, or the output is longer than `max_stdout` (a refusal,
/// never a truncated answer).
pub fn bounded(
    program: &str,
    args: &[&str],
    deadline: Duration,
    poll: Duration,
    max_stdout: usize,
) -> Option<Answer> {
    let mut child = Command::new(program)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let started = Instant::now();
    let mut stdout = child.stdout.take()?;
    let mut collected = Vec::new();
    let mut status: Option<ExitStatus> = None;
    let mut eof = false;
    let mut buffer = [0u8; 4096];
    loop {
        if status.is_none() {
            match child.try_wait() {
                Ok(Some(exited)) => status = Some(exited),
                Ok(None) => {}
                Err(_) => {
                    abandon(&mut child);
                    return None;
                }
            }
        }
        let left = deadline.saturating_sub(started.elapsed());
        if left.is_zero() {
            abandon(&mut child);
            return None;
        }
        // Poll before every read: once the child exits and a descendant keeps the write end
        // open, a read issued without readiness blocks on a pipe that never reaches end-of-file.
        // Readiness is what makes the blocking read safe inside the one deadline.
        let timeout = timespec(poll.min(left));
        let mut fds = [PollFd::new(&stdout, PollFlags::IN | PollFlags::HUP)];
        match rustix::event::poll(&mut fds, Some(&timeout)) {
            Ok(0) => {}
            Ok(_) => {
                if fds[0]
                    .revents()
                    .intersects(PollFlags::IN | PollFlags::HUP | PollFlags::ERR)
                {
                    match stdout.read(&mut buffer) {
                        Ok(0) => eof = true,
                        Ok(read) => {
                            collected.extend_from_slice(&buffer[..read]);
                            if collected.len() > max_stdout {
                                abandon(&mut child);
                                return None;
                            }
                        }
                        Err(_) => {
                            abandon(&mut child);
                            return None;
                        }
                    }
                }
            }
            Err(Errno::INTR) => {}
            Err(_) => {
                abandon(&mut child);
                return None;
            }
        }
        if eof {
            // End-of-file without an exit is a child that closed its stdout and kept running;
            // it is waited for inside the same deadline, never indefinitely.
            let exited = match status {
                Some(exited) => Some(exited),
                None => wait_for_exit(&mut child, started, deadline),
            };
            return exited.map(|exited| Answer {
                success: exited.success(),
                stdout: collected,
            });
        }
    }
}

/// Wait for a child that closed its stdout but did not exit, inside the caller's deadline.
fn wait_for_exit(child: &mut Child, started: Instant, deadline: Duration) -> Option<ExitStatus> {
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return Some(status),
            Ok(None) => {}
            Err(_) => return None,
        }
        let left = deadline.saturating_sub(started.elapsed());
        if left.is_zero() {
            abandon(child);
            return None;
        }
        std::thread::sleep(left.min(Duration::from_millis(10)));
    }
}

/// A `poll` timeout from a `Duration`.
fn timespec(timeout: Duration) -> Timespec {
    Timespec {
        tv_sec: i64::try_from(timeout.as_secs()).unwrap_or(i64::MAX),
        tv_nsec: i64::from(timeout.subsec_nanos()),
    }
}

/// Stop a child this function started, and reap it.
fn abandon(child: &mut Child) {
    let _ = child.kill();
    let _ = child.wait();
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use super::{bounded, Answer};

    const POLL: Duration = Duration::from_millis(5);
    const LONG: Duration = Duration::from_secs(10);

    #[test]
    fn a_child_that_answers_returns_its_stdout_and_its_status() {
        let answer = bounded("sh", &["-c", "printf hostobs"], LONG, POLL, 64)
            .expect("a child that runs and exits");
        assert_eq!(
            answer,
            Answer {
                success: true,
                stdout: b"hostobs".to_vec(),
            }
        );
        let failed = bounded("sh", &["-c", "exit 3"], LONG, POLL, 64)
            .expect("a child that fails still answers");
        assert!(
            !failed.success,
            "a non-zero exit is an answer, not a refusal"
        );
    }

    #[test]
    fn an_answer_longer_than_the_bound_is_refused_rather_than_truncated() {
        assert_eq!(
            bounded("sh", &["-c", "printf 0123456789"], LONG, POLL, 4),
            None
        );
    }

    #[test]
    fn a_program_that_cannot_be_started_has_no_answer() {
        assert_eq!(
            bounded("/hostobs-no-such-program", &[], LONG, POLL, 64),
            None
        );
    }

    #[test]
    fn a_grandchild_holding_the_stdout_pipe_does_not_outlive_the_deadline() {
        // The shell exits at once; its background `sleep` inherited the write end, so the pipe
        // never reaches end-of-file. A blocking stdout read here hangs for the sleep's whole
        // life — the mutation this test kills — while the fixed read polls and abandons at the
        // deadline. The sleep is 30 s so a regression fails by timeout, not by a hung suite.
        assert_eq!(
            bounded(
                "sh",
                &["-c", "sleep 30 & exit 0"],
                Duration::from_millis(50),
                POLL,
                64
            ),
            None
        );
    }

    #[test]
    fn a_child_that_writes_then_keeps_running_is_abandoned_at_the_deadline() {
        // A partial answer is not an answer: the child never exits and never closes stdout.
        assert_eq!(
            bounded(
                "sh",
                &["-c", "printf hostobs; sleep 30"],
                Duration::from_millis(50),
                POLL,
                64
            ),
            None
        );
    }

    #[test]
    fn a_child_that_writes_a_large_stream_is_bounded() {
        // The stream is charged against `max_stdout` as it is read, and the child is killed
        // when it exceeds the bound. Twenty kilobytes may fit in a pipe buffer, so this
        // witnesses the bound, not the drain; the drain is witnessed by
        // `a_child_that_writes_then_keeps_running_is_abandoned_at_the_deadline`.
        assert_eq!(
            bounded(
                "sh",
                &[
                    "-c",
                    "i=0; while [ $i -lt 20000 ]; do printf x; i=$((i+1)); done"
                ],
                LONG,
                POLL,
                64
            ),
            None
        );
    }

    #[test]
    fn a_child_that_closes_stdout_and_keeps_running_is_still_bounded() {
        assert_eq!(
            bounded(
                "sh",
                &["-c", "exec 1>&-; sleep 30"],
                Duration::from_millis(50),
                POLL,
                64
            ),
            None
        );
    }

    #[test]
    fn a_child_that_never_ends_is_abandoned_at_the_deadline() {
        assert_eq!(
            bounded(
                "sh",
                &["-c", "while :; do :; done"],
                Duration::from_millis(60),
                POLL,
                64
            ),
            None
        );
    }
}
