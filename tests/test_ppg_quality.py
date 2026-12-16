from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "crates" / "helmet-core" / "src"
QUALITY = CORE / "ppg" / "quality.rs"
PREPROCESS = CORE / "ppg" / "preprocess.rs"


class PpgQualityTests(unittest.TestCase):
    def test_ppg_quality_reports_invalid_and_saturated_windows(self):
        source = QUALITY.read_text(encoding="utf-8")
        self.assertIn("pub fn assess_window", source)
        self.assertIn("PPG_RAW_UNIT: &str = \"adc-counts\"", source)
        self.assertIn("pub enum PpgQualityState", source)
        self.assertIn("SATURATED", source)
        self.assertIn("MISSING", source)
        self.assertIn("STALE", source)
        self.assertIn("FIFO_OVERRUN", source)
        self.assertIn("SEQUENCE_GAP", source)
        self.assertIn("TIMESTAMP_GAP", source)
        self.assertIn("MOTION_DEGRADED", source)
        self.assertIn("MOTION_UNAVAILABLE", source)
        self.assertIn("assess_window_with_motion", source)
        self.assertIn("aligned_motion_context_can_degrade_window_without_dropping_samples", source)
        self.assertIn("saturated_raw_samples_are_reported_and_preserved", source)
        self.assertIn("mixed_profile_or_channel_provenance_invalidates_window", source)
        production = source.split("#[cfg(test)]", 1)[0]
        self.assertNotIn(".expect(", production)
        self.assertNotIn("unreachable!(", production)

    def test_ppg_preprocessing_preserves_raw_provenance(self):
        source = PREPROCESS.read_text(encoding="utf-8")
        self.assertIn("pub const MAX_FIR_TAPS: usize = 16", source)
        self.assertIn("pub struct FirConfig", source)
        self.assertIn("filter_id", source)
        self.assertIn("filter_version", source)
        self.assertIn("coefficient_source_id", source)
        self.assertIn("pub fn process_window", source)
        self.assertIn("invalid_sample_is_preserved_and_resets_filter_history", source)
        self.assertIn("profile_driver_configuration_or_calibration_change_resets_history", source)
        self.assertIn("window_output_is_bounded_and_one_to_one", source)
        self.assertIn("filtered_q15", source)
        self.assertIn("saturation: SaturationRule", source)
        self.assertNotIn("Vec<", source)
        self.assertNotIn("alloc::", source)

    def test_core_exposes_ppg_without_estimators_or_physiological_claims(self):
        library = (CORE / "lib.rs").read_text(encoding="utf-8")
        module = (CORE / "ppg" / "mod.rs").read_text(encoding="utf-8")
        combined = QUALITY.read_text(encoding="utf-8") + PREPROCESS.read_text(encoding="utf-8")
        self.assertIn("pub mod ppg;", library)
        self.assertIn("pub mod quality;", module)
        self.assertIn("pub mod preprocess;", module)
        self.assertNotIn("pub fn heart_rate", combined.lower())
        self.assertNotIn("pub fn spo2", combined.lower())
        self.assertIn("does not derive physiological estimates", QUALITY.read_text(encoding="utf-8"))
        self.assertIn("never silently drops", PREPROCESS.read_text(encoding="utf-8"))

    def test_quality_configuration_has_no_implicit_thresholds(self):
        source = QUALITY.read_text(encoding="utf-8")
        self.assertNotIn("impl Default for PpgQualityConfig", source)
        self.assertNotIn("impl Default for FirConfig", PREPROCESS.read_text(encoding="utf-8"))
        self.assertIn("pub max_timestamp_gap_us: u64", source)
        self.assertIn("pub max_invalid_permille: u16", source)
        self.assertIn("pub quality_config_version: u32", source)
        self.assertIn("INCOMPLETE_PROVENANCE", source)
        self.assertIn("pub saturation: SaturationRule", source)


if __name__ == "__main__":
    unittest.main()
