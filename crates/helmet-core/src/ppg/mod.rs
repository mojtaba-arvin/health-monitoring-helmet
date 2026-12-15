//! Profile-bound PPG signal quality and bounded preprocessing.
//!
//! This module stops before heart-rate/SpO2 estimation and before any
//! physiological, clinical, worker-safety or diagnostic claim.

pub mod preprocess;
pub mod quality;

pub use preprocess::{
    FirConfig, MAX_FIR_TAPS, PpgPreprocessor, PreprocessError, PreprocessStatus,
    ProcessedPpgSample,
};
pub use quality::{
    assess_window, assess_window_with_motion, FlatlineRule, MotionIndicator,
    PpgProvenance, PpgQualityConfig, PpgQualityFlags, PpgQualityReport,
    PpgQualityState, PpgRawSample, QualityError, SaturationRule,
    MAX_PPG_WINDOW_SAMPLES, MAX_SATURATION_CODES, PPG_RAW_UNIT,
};
