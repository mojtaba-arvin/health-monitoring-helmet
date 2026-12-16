//! Profile-bound PPG signal quality and bounded preprocessing.
//!
//! This module stops before heart-rate/SpO2 estimation and before any
//! physiological, clinical, worker-safety or diagnostic claim.

pub mod heart_rate;
pub mod preprocess;
pub mod spo2;
pub mod quality;

pub use heart_rate::{
    estimate_heart_rate, HeartRateConfidence, HeartRateConfig, HeartRateConfigError,
    HeartRateEstimate, HeartRateUnavailable, MAX_HEART_RATE_INTERVALS,
};

pub use preprocess::{
    FirConfig, PpgPreprocessor, PreprocessError, PreprocessStatus, ProcessedPpgSample, MAX_FIR_TAPS,
};
pub use quality::{
    assess_window, assess_window_with_motion, FlatlineRule, MotionIndicator, PpgProvenance,
    PpgQualityConfig, PpgQualityFlags, PpgQualityReport, PpgQualityState, PpgRawSample,
    QualityError, SaturationRule, MAX_PPG_WINDOW_SAMPLES, MAX_SATURATION_CODES, PPG_RAW_UNIT,
};

pub use spo2::{
    estimate_spo2, Spo2AlgorithmCalibration, Spo2CalibrationContext, Spo2Config,
    Spo2ConfigError, Spo2Estimate, Spo2OpticalBinding, Spo2Unavailable,
};
