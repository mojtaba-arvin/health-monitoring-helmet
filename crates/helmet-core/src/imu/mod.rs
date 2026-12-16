//! Hardware-neutral IMU motion features and candidate event policy.

/// Profile-configured mounting, unit conversion, and motion features.
pub mod motion;

/// Explicitly configured motion/fall-candidate state machine.
pub mod fall_candidate;
