//! Emits source provenance for the nRF52840 Dongle compile-only BSP.

use std::process::Command;

fn source_revision() -> String {
    if let Ok(output) = Command::new("git").args(["rev-parse", "HEAD"]).output() {
        if output.status.success() {
            let value = String::from_utf8_lossy(&output.stdout).trim().to_owned();
            if value.len() == 40 && value.bytes().all(|byte| byte.is_ascii_hexdigit()) {
                return value;
            }
        }
    }

    std::env::var("GITHUB_SHA")
        .ok()
        .filter(|value| value.len() == 40 && value.bytes().all(|byte| byte.is_ascii_hexdigit()))
        .unwrap_or_else(|| "0000000000000000000000000000000000000000".to_owned())
}

fn main() {
    println!("cargo:rustc-env=GIT_COMMIT_SHA={}", source_revision());
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=memory.x");
    println!("cargo:rerun-if-env-changed=GITHUB_SHA");
}
