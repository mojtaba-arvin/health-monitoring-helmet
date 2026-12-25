//! Build script for the STM32H753ZI compile-only BSP.

use std::{env, fs, path::PathBuf};

fn main() {
    let out_dir = PathBuf::from(env::var_os("OUT_DIR").expect("OUT_DIR is set by Cargo"));
    fs::copy("memory.x", out_dir.join("memory.x"))
        .expect("copy the NUCLEO-H753ZI memory map into the linker search directory");
    println!("cargo:rustc-link-search={}", out_dir.display());
    println!("cargo:rerun-if-changed=memory.x");
}
