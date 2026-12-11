fn main() {
    // cortex-m-rt's link.x includes memory.x; make the firmware package directory
    // available to the target linker without relying on the caller's working directory.
    println!("cargo:rustc-link-search={}", env!("CARGO_MANIFEST_DIR"));
    println!("cargo:rerun-if-changed=memory.x");
}
