//! The side-effect boundary of hostobs.
//!
//! `tools/check-lints.py` allows a child process and a filesystem write only in this
//! package and in `crates/store/src/fsio.rs`, so the one child the probe starts for
//! `resource-limits/1` lives in [`command`].

pub mod command;

pub fn package_name() -> &'static str {
    env!("CARGO_PKG_NAME")
}

#[cfg(test)]
mod tests {
    #[test]
    fn package_identity_matches_the_workspace_boundary() {
        assert_eq!(super::package_name(), "hostobs-act");
    }
}
