//! The probe's one child-process boundary.
//!
//! `tools/check-lints.py` refuses `Command::new` outside this package and
//! `crates/store/src/fsio.rs`: starting a child is a capability the plan confines to the
//! side-effect boundary. The single child hostobs starts — systemd's own `systemctl show`,
//! for `resource-limits/1` — is therefore started here and nowhere else.

use std::io::Read;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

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
/// `None` is every way the answer is *not* established: the program cannot be started, the
/// child is still running at `deadline` (it is killed and reaped), waiting fails, or the
/// output is longer than `max_stdout` (a refusal, never a truncated answer).
///
/// The child's stdout is read after it exits, because the probe's one child prints a single
/// short record and the deadline is what bounds the wait; a caller whose child may print
/// more than the pipe buffer holds must drain it while it runs instead.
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
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) if started.elapsed() >= deadline => {
                abandon(&mut child);
                return None;
            }
            Ok(None) => std::thread::sleep(poll),
            Err(_) => {
                abandon(&mut child);
                return None;
            }
        }
    };
    let mut stdout = Vec::new();
    let bound = u64::try_from(max_stdout.saturating_add(1)).ok()?;
    child
        .stdout
        .take()?
        .take(bound)
        .read_to_end(&mut stdout)
        .ok()?;
    if stdout.len() > max_stdout {
        return None;
    }
    Some(Answer {
        success: status.success(),
        stdout,
    })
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
