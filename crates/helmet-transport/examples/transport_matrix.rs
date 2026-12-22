//! Deterministic software-only transport matrix replay example.

use std::error::Error;
use std::str::FromStr;

use helmet_transport::{
    SimulatedTransport, SimulatedTransportConfig, TransportKind, TransportProvider,
};

fn main() -> Result<(), Box<dyn Error>> {
    let seed = std::env::args()
        .nth(1)
        .map(|value| u64::from_str(&value))
        .transpose()?
        .unwrap_or(20261222);

    for kind in TransportKind::ALL {
        let mut provider =
            SimulatedTransport::new(kind, SimulatedTransportConfig::fixture(seed, 17))?;
        let status = provider.status();
        let receipt = provider.send(b"synthetic-frame")?;

        println!(
            "{}|{}|{}|{}|{}|{}|{}|{}",
            kind.as_str(),
            status.availability.as_str(),
            status.signal_quality.quality_percent,
            status.performance.latency_ms,
            status.performance.bandwidth_kbps,
            status.capabilities.max_payload_bytes,
            receipt.sequence,
            status.evidence_scope.as_str()
        );
    }

    Ok(())
}
