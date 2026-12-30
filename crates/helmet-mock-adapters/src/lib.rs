#![forbid(unsafe_code)]
//! Static, typed mock adapters bound to an exact hardware-profile revision.
//!
//! The resolver selects only built-in adapter implementations. It never loads
//! driver code, plugins, shared libraries, firmware, or executable artifacts.
//! Every returned binding is explicitly software-simulation-only.

use std::string::String;
use std::vec::Vec;

use helmet_core::{InputStatus, SequenceNumber, TimestampMicros};
use helmet_hal::platform::compatibility::{
    resolve_compatibility, startup_gate, ApplicationRequirements, BusDescriptor,
    CompatibilityProfile, Interface,
};
use helmet_hal::platform::driver_catalog::{
    DriverCatalog, DriverConformance, DriverManifest, DriverQuery, DriverResolutionError,
    DriverVersion, ProfileSchemaRange, VersionRange,
};
use helmet_hal::platform::profile_validation::CompatibilityStatus;
use helmet_hal::platform::{
    CapabilitySet, ComponentIdentity, DeviceDescriptor, HardwareProfile, PlatformCapability,
};
use helmet_hal::{
    EnvironmentalPort, EnvironmentalSample, ImuPort, ImuSample, PpgPort, PpgSample, SampleMetadata,
    SampleRead,
};
use helmet_location::{
    EvidenceClass, LocationEstimate, LocationProvider, LocationSource, UnknownReason,
    UtcTimestampMicros,
};
use helmet_transport::{
    EvidenceScope, ReconnectReceipt, SendReceipt, SimulatedTransport, SimulatedTransportConfig,
    TransportError, TransportKind, TransportProvider, TransportStatus,
};

/// Exact immutable profile revision used to select a simulation scenario.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProfileRevisionRef<'a> {
    /// Stable profile identifier.
    pub profile_id: &'a str,
    /// Positive profile revision number.
    pub revision: u64,
    /// Lowercase SHA-256 digest of the canonical profile revision.
    pub sha256: &'a str,
}

impl ProfileRevisionRef<'_> {
    /// Validate the profile identity and its canonical content digest.
    pub fn validate(&self) -> Result<(), ResolveError> {
        if self.profile_id.trim().is_empty()
            || self.revision == 0
            || self.sha256.len() != 64
            || !self
                .sha256
                .bytes()
                .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        {
            return Err(ResolveError::InvalidProfileRevision);
        }
        Ok(())
    }
}

/// Deterministic simulation inputs derived from one exact profile revision.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SimulationScenario {
    /// Non-zero scenario identifier derived from the profile digest.
    pub scenario_id: u32,
    /// Fixed seed derived from the profile digest.
    pub seed: u64,
    /// Bounded number of frames in the default virtual-device scenario.
    pub frame_count: u32,
    /// Timestamp interval between synthetic frames, in microseconds.
    pub timestamp_step_us: u32,
    /// Evidence boundary for this scenario.
    pub evidence_scope: EvidenceScope,
}

impl SimulationScenario {
    /// Select a stable scenario from the exact profile revision digest.
    pub fn for_revision(revision: ProfileRevisionRef<'_>) -> Result<Self, ResolveError> {
        revision.validate()?;
        let scenario_id = u32::from_str_radix(&revision.sha256[..8], 16)
            .map_err(|_| ResolveError::InvalidProfileRevision)?
            .max(1);
        let seed = u64::from_str_radix(&revision.sha256[8..24], 16)
            .map_err(|_| ResolveError::InvalidProfileRevision)?
            .max(1);
        Ok(Self {
            scenario_id,
            seed,
            frame_count: 64,
            timestamp_step_us: 10_000,
            evidence_scope: EvidenceScope::SoftwareSimulationOnly,
        })
    }
}

/// Supported, statically linked mock-adapter families.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum MockAdapterKind {
    /// Raw photoplethysmography samples.
    Ppg,
    /// Raw six-axis inertial samples.
    Imu,
    /// Explicitly simulated GNSS location estimates.
    Gnss,
    /// Raw environmental sensor samples.
    Environment,
    /// Simulated Bluetooth Low Energy transport.
    Ble,
    /// Simulated IP transport over a declared Wi-Fi fixture.
    Ip,
}

impl MockAdapterKind {
    /// Every adapter family compiled into this crate.
    pub const ALL: [Self; 6] = [
        Self::Ppg,
        Self::Imu,
        Self::Gnss,
        Self::Environment,
        Self::Ble,
        Self::Ip,
    ];

    /// Resolve a project-owned role to a built-in adapter or fail closed.
    pub fn for_role(role: &str) -> Result<Self, ResolveError> {
        match role {
            "ppg" => Ok(Self::Ppg),
            "imu" => Ok(Self::Imu),
            "gnss" => Ok(Self::Gnss),
            "environment" | "environmental" | "bme280" => Ok(Self::Environment),
            "ble" => Ok(Self::Ble),
            "ip" => Ok(Self::Ip),
            _ => Err(ResolveError::UnsupportedAdapterRole),
        }
    }

    /// Stable adapter identifier recorded in the resolved binding.
    pub const fn adapter_id(self) -> &'static str {
        match self {
            Self::Ppg => "org.openhelmet.mock.ppg",
            Self::Imu => "org.openhelmet.mock.imu",
            Self::Gnss => "org.openhelmet.mock.gnss",
            Self::Environment => "org.openhelmet.mock.environment",
            Self::Ble => "org.openhelmet.mock.ble",
            Self::Ip => "org.openhelmet.mock.ip",
        }
    }

    /// Exact version of the statically linked mock adapter.
    pub const fn adapter_version(self) -> DriverVersion {
        DriverVersion::new(1, 0, 0)
    }

    /// Whether this adapter requires an exact hardware driver-catalog match.
    pub const fn requires_driver(self) -> bool {
        matches!(self, Self::Ppg | Self::Imu | Self::Gnss | Self::Environment)
    }

    /// Underlying transport kind, when this binding represents a transport.
    pub const fn transport_kind(self) -> Option<TransportKind> {
        match self {
            Self::Ble => Some(TransportKind::Ble),
            Self::Ip => Some(TransportKind::Wifi),
            Self::Ppg | Self::Imu | Self::Gnss | Self::Environment => None,
        }
    }
}

/// Exact hardware-driver binding selected by the native driver catalog.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DriverBinding {
    /// Exact driver identifier returned by the catalog.
    pub driver_id: String,
    /// Exact driver version returned by the catalog.
    pub version: DriverVersion,
    /// Compatible profile-local bus selected by the catalog.
    pub bus_id: String,
}

/// Immutable metadata describing one exact mock adapter binding.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AdapterBinding {
    /// Profile-local device or transport instance identifier.
    pub instance_id: String,
    /// Project-owned device or transport role.
    pub role: String,
    /// Stable built-in adapter identifier.
    pub adapter_id: &'static str,
    /// Exact built-in adapter version.
    pub adapter_version: DriverVersion,
    /// Exact hardware driver binding, absent only for transport adapters.
    pub driver: Option<DriverBinding>,
    /// Underlying simulated transport, when applicable.
    pub transport_kind: Option<TransportKind>,
    /// Scenario identifier derived from the exact profile revision.
    pub scenario_id: u32,
    /// Evidence boundary attached to every mock binding.
    pub evidence_scope: EvidenceScope,
    /// Mock bindings can never satisfy physical HIL evidence.
    pub physical_hil_eligible: bool,
}

/// A statically typed mock implementation paired with its exact binding.
#[derive(Clone, Debug)]
pub struct ResolvedAdapterBinding {
    /// Immutable adapter identity and provenance.
    pub binding: AdapterBinding,
    /// Compiled mock implementation; no dynamic loader is involved.
    pub adapter: MockAdapter,
}

/// A profile revision resolved to exact mock adapters and a deterministic scenario.
#[derive(Clone, Debug)]
pub struct ResolvedProfile {
    /// Stable profile identifier.
    pub profile_id: String,
    /// Exact profile revision number.
    pub revision: u64,
    /// Canonical profile revision digest.
    pub sha256: String,
    /// Scenario selected from this exact profile revision.
    pub scenario: SimulationScenario,
    /// Typed mock bindings in the caller's deterministic request order.
    pub bindings: Vec<ResolvedAdapterBinding>,
}

/// A profile revision that passed the same compatibility and adapter checks.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ProfileAlternative {
    /// Stable alternative profile identifier.
    pub profile_id: String,
    /// Exact alternative profile revision.
    pub revision: u64,
    /// Canonical digest of the alternative profile revision.
    pub sha256: String,
}

/// One requested device or transport binding.
#[derive(Clone, Copy, Debug)]
pub struct DeviceBindingRequest<'a> {
    /// Profile-local instance identifier.
    pub instance_id: &'a str,
    /// Project-owned adapter role.
    pub role: &'a str,
    /// Exact driver query for sensor roles; transport roles do not use a driver.
    pub driver_query: Option<DriverQuery<'a>>,
}

/// Candidate profile data used for compatible-alternative suggestions.
#[derive(Clone, Copy, Debug)]
pub struct ProfileCandidate<'a> {
    /// Exact candidate profile revision.
    pub revision: ProfileRevisionRef<'a>,
    /// Candidate's declarative hardware compatibility profile.
    pub compatibility_profile: &'a CompatibilityProfile<'a>,
    /// Candidate's application requirements.
    pub requirements: &'a ApplicationRequirements<'a>,
    /// Exact device and transport requests for the candidate.
    pub requests: &'a [DeviceBindingRequest<'a>],
}

/// Stable error returned when profile-to-mock resolution cannot be completed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ResolveError {
    /// Profile ID, revision, or canonical digest is invalid.
    InvalidProfileRevision,
    /// No adapter binding requests were supplied.
    NoAdapterRequests,
    /// A binding request has an empty or inconsistent identity.
    InvalidBindingRequest,
    /// The same profile-local instance was requested more than once.
    DuplicateInstanceId,
    /// A cataloged sensor role omitted its exact driver query.
    MissingDriverQuery,
    /// A transport role incorrectly supplied a hardware driver query.
    UnexpectedDriverQuery,
    /// No prebuilt adapter exists for the requested role.
    UnsupportedAdapterRole,
    /// A declared hardware device has no corresponding mock binding.
    MissingAdapterBinding,
    /// The hardware profile is incompatible or indeterminate.
    IncompatibleProfile(CompatibilityStatus),
    /// The exact hardware driver could not be resolved.
    Driver(DriverResolutionError),
    /// A deterministic transport fixture could not be constructed.
    TransportConfiguration,
}

/// Resolver that binds compatible profile devices to static mock implementations.
#[derive(Clone, Copy, Debug)]
pub struct ProfileMockResolver<'catalog> {
    catalog: DriverCatalog<'catalog>,
}

impl<'catalog> ProfileMockResolver<'catalog> {
    /// Create a resolver over one immutable, validated driver catalog.
    pub const fn new(catalog: DriverCatalog<'catalog>) -> Self {
        Self { catalog }
    }

    /// Resolve one profile revision to exact, versioned mock adapters.
    pub fn resolve<'a>(
        &self,
        revision: ProfileRevisionRef<'a>,
        profile: &CompatibilityProfile<'a>,
        requirements: &ApplicationRequirements<'a>,
        requests: &[DeviceBindingRequest<'a>],
    ) -> Result<ResolvedProfile, ResolveError> {
        revision.validate()?;
        if profile.hardware.profile_id != revision.profile_id {
            return Err(ResolveError::InvalidProfileRevision);
        }
        if requests.is_empty() {
            return Err(ResolveError::NoAdapterRequests);
        }

        let report = resolve_compatibility::<64>(profile, requirements);
        startup_gate(&report).map_err(ResolveError::IncompatibleProfile)?;
        let scenario = SimulationScenario::for_revision(revision)?;
        let mut bindings = Vec::with_capacity(requests.len());

        for (index, request) in requests.iter().enumerate() {
            if request.instance_id.trim().is_empty()
                || request.role.trim().is_empty()
                || request
                    .driver_query
                    .is_some_and(|query| query.device_role != request.role)
            {
                return Err(ResolveError::InvalidBindingRequest);
            }
            if requests[..index]
                .iter()
                .any(|previous| previous.instance_id == request.instance_id)
            {
                return Err(ResolveError::DuplicateInstanceId);
            }

            let kind = MockAdapterKind::for_role(request.role)?;
            let driver = if kind.requires_driver() {
                let query = request
                    .driver_query
                    .ok_or(ResolveError::MissingDriverQuery)?;
                let resolved = self
                    .catalog
                    .resolve(&query, profile)
                    .map_err(ResolveError::Driver)?;
                Some(DriverBinding {
                    driver_id: resolved.manifest.driver_id.to_owned(),
                    version: resolved.manifest.version,
                    bus_id: resolved.bus_id.to_owned(),
                })
            } else {
                if request.driver_query.is_some() {
                    return Err(ResolveError::UnexpectedDriverQuery);
                }
                None
            };

            let adapter = build_mock_adapter(kind, scenario)?;
            bindings.push(ResolvedAdapterBinding {
                binding: AdapterBinding {
                    instance_id: request.instance_id.to_owned(),
                    role: request.role.to_owned(),
                    adapter_id: kind.adapter_id(),
                    adapter_version: kind.adapter_version(),
                    driver,
                    transport_kind: kind.transport_kind(),
                    scenario_id: scenario.scenario_id,
                    evidence_scope: EvidenceScope::SoftwareSimulationOnly,
                    physical_hil_eligible: false,
                },
                adapter,
            });
        }

        for device in profile.hardware.devices {
            if !bindings.iter().any(|binding| {
                binding.binding.instance_id == device.instance_id
                    && binding.binding.role == device.role
            }) {
                return Err(ResolveError::MissingAdapterBinding);
            }
        }

        Ok(ResolvedProfile {
            profile_id: revision.profile_id.to_owned(),
            revision: revision.revision,
            sha256: revision.sha256.to_owned(),
            scenario,
            bindings,
        })
    }

    /// Suggest only alternatives that pass compatibility and exact adapter resolution.
    pub fn suggest_compatible_alternatives<'a>(
        &self,
        current_profile_id: &str,
        candidates: &[ProfileCandidate<'a>],
    ) -> Vec<ProfileAlternative> {
        let mut alternatives = Vec::new();
        for candidate in candidates {
            if candidate.revision.profile_id == current_profile_id {
                continue;
            }
            if self
                .resolve(
                    candidate.revision,
                    candidate.compatibility_profile,
                    candidate.requirements,
                    candidate.requests,
                )
                .is_ok()
            {
                alternatives.push(ProfileAlternative {
                    profile_id: candidate.revision.profile_id.to_owned(),
                    revision: candidate.revision.revision,
                    sha256: candidate.revision.sha256.to_owned(),
                });
            }
        }
        alternatives.sort_by(|left, right| {
            left.profile_id
                .cmp(&right.profile_id)
                .then(left.revision.cmp(&right.revision))
        });
        alternatives.dedup_by(|left, right| {
            left.profile_id == right.profile_id && left.revision == right.revision
        });
        alternatives
    }
}

/// One compiled mock adapter implementation.
#[derive(Clone, Debug)]
pub enum MockAdapter {
    /// Typed raw PPG sample provider.
    Ppg(MockPpgAdapter),
    /// Typed raw inertial sample provider.
    Imu(MockImuAdapter),
    /// Typed simulated GNSS location provider.
    Gnss(MockGnssAdapter),
    /// Typed raw environmental sample provider.
    Environment(MockEnvironmentAdapter),
    /// Simulated BLE transport provider.
    Ble(MockBleAdapter),
    /// Simulated IP-over-Wi-Fi transport provider.
    Ip(MockIpAdapter),
}

impl MockAdapter {
    /// Return the static adapter family represented by this implementation.
    pub const fn kind(&self) -> MockAdapterKind {
        match self {
            Self::Ppg(_) => MockAdapterKind::Ppg,
            Self::Imu(_) => MockAdapterKind::Imu,
            Self::Gnss(_) => MockAdapterKind::Gnss,
            Self::Environment(_) => MockAdapterKind::Environment,
            Self::Ble(_) => MockAdapterKind::Ble,
            Self::Ip(_) => MockAdapterKind::Ip,
        }
    }

    /// Return the non-promotable evidence boundary for this mock.
    pub const fn evidence_scope(&self) -> EvidenceScope {
        EvidenceScope::SoftwareSimulationOnly
    }
}

/// Typed PPG mock returning raw synthetic optical counts.
#[derive(Clone, Copy, Debug)]
pub struct MockPpgAdapter {
    sample: PpgSample,
}

impl MockPpgAdapter {
    /// Create a deterministic raw PPG sample for one scenario.
    pub fn new(scenario: SimulationScenario) -> Self {
        Self {
            sample: PpgSample {
                metadata: SampleMetadata {
                    timestamp: TimestampMicros(scenario.seed),
                    sequence: SequenceNumber(1),
                    status: InputStatus::Valid,
                },
                channel_id: 0,
                led_slot_id: 0,
                raw_count: (scenario.seed & 0xffff) as u32,
                configuration_id: scenario.scenario_id,
            },
        }
    }
}

impl PpgPort for MockPpgAdapter {
    fn status(&self) -> InputStatus {
        InputStatus::Valid
    }

    fn read(&mut self) -> SampleRead<PpgSample> {
        SampleRead::Sample(self.sample)
    }
}

/// Typed IMU mock returning raw synthetic acceleration and angular-rate counts.
#[derive(Clone, Copy, Debug)]
pub struct MockImuAdapter {
    sample: ImuSample,
}

impl MockImuAdapter {
    /// Create a deterministic raw IMU sample for one scenario.
    pub fn new(scenario: SimulationScenario) -> Self {
        Self {
            sample: ImuSample {
                metadata: SampleMetadata {
                    timestamp: TimestampMicros(scenario.seed),
                    sequence: SequenceNumber(1),
                    status: InputStatus::Valid,
                },
                acceleration_counts: [0, 0, 16_384],
                angular_rate_counts: [0, 0, 0],
                configuration_id: scenario.scenario_id,
            },
        }
    }
}

impl ImuPort for MockImuAdapter {
    fn status(&self) -> InputStatus {
        InputStatus::Valid
    }

    fn read(&mut self) -> SampleRead<ImuSample> {
        SampleRead::Sample(self.sample)
    }
}

/// Typed environmental mock returning raw synthetic sensor counts.
#[derive(Clone, Copy, Debug)]
pub struct MockEnvironmentAdapter {
    sample: EnvironmentalSample,
}

impl MockEnvironmentAdapter {
    /// Create a deterministic raw environmental sample for one scenario.
    pub fn new(scenario: SimulationScenario) -> Self {
        Self {
            sample: EnvironmentalSample {
                metadata: SampleMetadata {
                    timestamp: TimestampMicros(scenario.seed),
                    sequence: SequenceNumber(1),
                    status: InputStatus::Valid,
                },
                raw_temperature: Some(25_000),
                raw_pressure: Some(100_000),
                raw_humidity: Some(5_000),
                raw_gas_resistance: None,
                calibration_id: scenario.scenario_id,
                configuration_id: scenario.scenario_id,
            },
        }
    }
}

impl EnvironmentalPort for MockEnvironmentAdapter {
    fn status(&self) -> InputStatus {
        InputStatus::Valid
    }

    fn read(&mut self) -> SampleRead<EnvironmentalSample> {
        SampleRead::Sample(self.sample)
    }
}

/// GNSS mock that reports an explicitly simulated, unknown position.
#[derive(Clone, Copy, Debug)]
pub struct MockGnssAdapter {
    scenario_id: u32,
    seed: u64,
}

impl MockGnssAdapter {
    /// Create a GNSS mock bound to one deterministic profile scenario.
    pub const fn new(scenario: SimulationScenario) -> Self {
        Self {
            scenario_id: scenario.scenario_id,
            seed: scenario.seed,
        }
    }

    /// Return the exact scenario identity used by this provider.
    pub const fn scenario_id(&self) -> u32 {
        self.scenario_id
    }

    /// Return the deterministic seed used by this provider.
    pub const fn seed(&self) -> u64 {
        self.seed
    }
}

impl LocationProvider for MockGnssAdapter {
    fn source(&self) -> LocationSource {
        LocationSource::Gnss
    }

    fn estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate {
        LocationEstimate::unknown(
            LocationSource::Gnss,
            EvidenceClass::Simulated,
            UnknownReason::InsufficientEvidence,
            now_utc,
        )
    }
}

/// Typed transport mock for Bluetooth Low Energy.
#[derive(Clone, Debug)]
pub struct MockBleAdapter {
    inner: SimulatedTransport,
}

impl MockBleAdapter {
    /// Create a deterministic software-only BLE transport fixture.
    pub fn new(scenario: SimulationScenario) -> Result<Self, ResolveError> {
        let config = SimulatedTransportConfig::fixture(scenario.seed, scenario.scenario_id);
        let inner = SimulatedTransport::new(TransportKind::Ble, config)
            .map_err(|_| ResolveError::TransportConfiguration)?;
        Ok(Self { inner })
    }
}

impl TransportProvider for MockBleAdapter {
    fn status(&self) -> TransportStatus {
        self.inner.status()
    }

    fn send(&mut self, payload: &[u8]) -> Result<SendReceipt, TransportError> {
        self.inner.send(payload)
    }

    fn reconnect(&mut self) -> Result<ReconnectReceipt, TransportError> {
        self.inner.reconnect()
    }
}

/// IP protocol represented by the software-only network adapter.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum IpProtocol {
    /// Transmission Control Protocol fixture.
    Tcp,
    /// User Datagram Protocol fixture.
    Udp,
}

/// Typed IP mock using the existing Wi-Fi software transport fixture.
#[derive(Clone, Debug)]
pub struct MockIpAdapter {
    inner: SimulatedTransport,
    protocol: IpProtocol,
}

impl MockIpAdapter {
    /// Create a deterministic IP-over-Wi-Fi software fixture.
    pub fn new(scenario: SimulationScenario) -> Result<Self, ResolveError> {
        let config = SimulatedTransportConfig::fixture(scenario.seed, scenario.scenario_id);
        let inner = SimulatedTransport::new(TransportKind::Wifi, config)
            .map_err(|_| ResolveError::TransportConfiguration)?;
        Ok(Self {
            inner,
            protocol: IpProtocol::Udp,
        })
    }

    /// Return the configured IP protocol.
    pub const fn protocol(&self) -> IpProtocol {
        self.protocol
    }
}

impl TransportProvider for MockIpAdapter {
    fn status(&self) -> TransportStatus {
        self.inner.status()
    }

    fn send(&mut self, payload: &[u8]) -> Result<SendReceipt, TransportError> {
        self.inner.send(payload)
    }

    fn reconnect(&mut self) -> Result<ReconnectReceipt, TransportError> {
        self.inner.reconnect()
    }
}

fn build_mock_adapter(
    kind: MockAdapterKind,
    scenario: SimulationScenario,
) -> Result<MockAdapter, ResolveError> {
    match kind {
        MockAdapterKind::Ppg => Ok(MockAdapter::Ppg(MockPpgAdapter::new(scenario))),
        MockAdapterKind::Imu => Ok(MockAdapter::Imu(MockImuAdapter::new(scenario))),
        MockAdapterKind::Gnss => Ok(MockAdapter::Gnss(MockGnssAdapter::new(scenario))),
        MockAdapterKind::Environment => Ok(MockAdapter::Environment(MockEnvironmentAdapter::new(
            scenario,
        ))),
        MockAdapterKind::Ble => Ok(MockAdapter::Ble(MockBleAdapter::new(scenario)?)),
        MockAdapterKind::Ip => Ok(MockAdapter::Ip(MockIpAdapter::new(scenario)?)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_hal::platform::compatibility::{BusDescriptor, CompatibilityProfile};
    use helmet_hal::platform::driver_catalog::{
        DriverManifest, DriverVersion, ProfileSchemaRange, VersionRange,
    };
    use helmet_hal::platform::{
        CapabilitySet, ComponentIdentity, DeviceDescriptor, HardwareProfile, PlatformCapability,
        ProfileRequirements,
    };

    const VERSION: DriverVersion = DriverVersion::new(1, 0, 0);
    const SPI: CapabilitySet = CapabilitySet::EMPTY.with(PlatformCapability::Spi);
    const ROLES: &[&str] = &["environment", "gnss", "imu", "ppg", "unknown-role"];
    const INTERFACES: &[Interface] = &[Interface::Spi];

    const MANIFEST: DriverManifest = DriverManifest {
        driver_id: "example.mock.sensor",
        version: VERSION,
        vendor: "Example",
        model: "Mock Sensor Family",
        source_url: "https://example.invalid/mock-driver",
        source_revision: "fixture-revision",
        supported_roles: ROLES,
        supported_interfaces: INTERFACES,
        required_capabilities: SPI,
        minimum_bus_frequency_hz: None,
        profile_schema: ProfileSchemaRange {
            minimum: 1,
            maximum: 1,
        },
        firmware_compatibility: VersionRange {
            minimum: VERSION,
            maximum: VERSION,
        },
        toolchain_compatibility: VersionRange {
            minimum: VERSION,
            maximum: VERSION,
        },
        license_spdx: "Apache-2.0",
        firmware_blobs: &[],
        source_redistribution_allowed: true,
        firmware_redistribution_allowed: true,
        dependencies: &[],
        conformance: DriverConformance::InterfaceContract,
        known_limitations: &["Fixture-only manifest; not a production driver claim."],
    };
    static MANIFESTS: [DriverManifest; 1] = [MANIFEST];
    static CATALOG: DriverCatalog<'static> = DriverCatalog::new(&MANIFESTS);

    const BOARD: ComponentIdentity<'static> = ComponentIdentity {
        vendor: "Example",
        model: "Virtual Carrier",
        revision: None,
    };
    const PROCESSOR: ComponentIdentity<'static> = ComponentIdentity {
        vendor: "Example",
        model: "Virtual MCU",
        revision: None,
    };
    const DEVICES: [DeviceDescriptor<'static>; 4] = [
        DeviceDescriptor {
            instance_id: "ppg-front",
            role: "ppg",
            identity: ComponentIdentity {
                vendor: "Example",
                model: "PPG",
                revision: None,
            },
            driver_id: "example.mock.sensor",
            driver_version: "1.0.0",
            required_capabilities: SPI,
        },
        DeviceDescriptor {
            instance_id: "imu-main",
            role: "imu",
            identity: ComponentIdentity {
                vendor: "Example",
                model: "IMU",
                revision: None,
            },
            driver_id: "example.mock.sensor",
            driver_version: "1.0.0",
            required_capabilities: SPI,
        },
        DeviceDescriptor {
            instance_id: "gnss-main",
            role: "gnss",
            identity: ComponentIdentity {
                vendor: "Example",
                model: "GNSS",
                revision: None,
            },
            driver_id: "example.mock.sensor",
            driver_version: "1.0.0",
            required_capabilities: SPI,
        },
        DeviceDescriptor {
            instance_id: "environment-main",
            role: "environment",
            identity: ComponentIdentity {
                vendor: "Example",
                model: "Environment",
                revision: None,
            },
            driver_id: "example.mock.sensor",
            driver_version: "1.0.0",
            required_capabilities: SPI,
        },
    ];
    const HARDWARE: HardwareProfile<'static> = HardwareProfile {
        schema_version: 1,
        profile_id: "fixture-profile",
        board: BOARD,
        processor: PROCESSOR,
        capabilities: SPI,
        devices: &DEVICES,
    };
    const BUSSES: [BusDescriptor<'static>; 1] = [BusDescriptor {
        id: "spi0",
        interface: Interface::Spi,
        max_frequency_hz: Some(8_000_000),
    }];
    const PROFILE: CompatibilityProfile<'static> = CompatibilityProfile {
        hardware: &HARDWARE,
        buses: &BUSSES,
        pins: &[],
        clocks: &[],
        rails: &[],
        resources: None,
    };
    const DEVICE_ROLES: &[&str] = &["ppg", "imu", "gnss", "environment"];
    const PROFILE_REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
        platform_capabilities: SPI,
        device_roles: DEVICE_ROLES,
    };
    const APP_REQUIREMENTS: ApplicationRequirements<'static> = ApplicationRequirements {
        base: PROFILE_REQUIREMENTS,
        devices: &[],
        features: &[],
        resources: None,
    };

    const fn query(role: &'static str) -> DriverQuery<'static> {
        DriverQuery {
            driver_id: "example.mock.sensor",
            version: VERSION,
            device_role: role,
            interface: Interface::Spi,
            profile_schema_version: 1,
            firmware_version: VERSION,
            rust_toolchain_version: VERSION,
            minimum_conformance: DriverConformance::InterfaceContract,
            require_redistributable: false,
        }
    }

    const REQUESTS: [DeviceBindingRequest<'static>; 6] = [
        DeviceBindingRequest {
            instance_id: "ppg-front",
            role: "ppg",
            driver_query: Some(query("ppg")),
        },
        DeviceBindingRequest {
            instance_id: "imu-main",
            role: "imu",
            driver_query: Some(query("imu")),
        },
        DeviceBindingRequest {
            instance_id: "gnss-main",
            role: "gnss",
            driver_query: Some(query("gnss")),
        },
        DeviceBindingRequest {
            instance_id: "environment-main",
            role: "environment",
            driver_query: Some(query("environment")),
        },
        DeviceBindingRequest {
            instance_id: "ble-link",
            role: "ble",
            driver_query: None,
        },
        DeviceBindingRequest {
            instance_id: "ip-link",
            role: "ip",
            driver_query: None,
        },
    ];
    const UNKNOWN_REQUESTS: [DeviceBindingRequest<'static>; 7] = [
        REQUESTS[0],
        REQUESTS[1],
        REQUESTS[2],
        REQUESTS[3],
        REQUESTS[4],
        REQUESTS[5],
        DeviceBindingRequest {
            instance_id: "unsupported",
            role: "unknown-role",
            driver_query: Some(query("unknown-role")),
        },
    ];

    const SHA_A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const SHA_B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    const SHA_C: &str = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";

    fn revision_a() -> ProfileRevisionRef<'static> {
        ProfileRevisionRef {
            profile_id: "fixture-profile",
            revision: 7,
            sha256: SHA_A,
        }
    }

    fn revision_b() -> ProfileRevisionRef<'static> {
        ProfileRevisionRef {
            profile_id: "fixture-profile",
            revision: 8,
            sha256: SHA_B,
        }
    }

    #[test]
    fn resolved_profile_contains_exact_versioned_adapter_bindings() {
        let resolver = ProfileMockResolver::new(CATALOG);
        let resolved = resolver
            .resolve(revision_a(), &PROFILE, &APP_REQUIREMENTS, &REQUESTS)
            .expect("fixture profile should resolve");

        assert_eq!(resolved.profile_id, "fixture-profile");
        assert_eq!(resolved.revision, 7);
        assert_eq!(resolved.sha256, SHA_A);
        assert_eq!(resolved.bindings.len(), 6);
        assert_eq!(
            resolved.scenario,
            SimulationScenario::for_revision(revision_a()).unwrap()
        );

        let expected = [
            ("ppg", MockAdapterKind::Ppg, "org.openhelmet.mock.ppg"),
            ("imu", MockAdapterKind::Imu, "org.openhelmet.mock.imu"),
            ("gnss", MockAdapterKind::Gnss, "org.openhelmet.mock.gnss"),
            (
                "environment",
                MockAdapterKind::Environment,
                "org.openhelmet.mock.environment",
            ),
            ("ble", MockAdapterKind::Ble, "org.openhelmet.mock.ble"),
            ("ip", MockAdapterKind::Ip, "org.openhelmet.mock.ip"),
        ];
        for (binding, (role, kind, adapter_id)) in resolved.bindings.iter().zip(expected) {
            assert_eq!(binding.binding.role, role);
            assert_eq!(binding.binding.adapter_id, adapter_id);
            assert_eq!(binding.binding.adapter_version, VERSION);
            assert_eq!(binding.adapter.kind(), kind);
            assert_eq!(binding.binding.scenario_id, resolved.scenario.scenario_id);
            assert_eq!(
                binding.binding.evidence_scope,
                EvidenceScope::SoftwareSimulationOnly
            );
            assert!(!binding.binding.physical_hil_eligible);
        }

        let ppg = &resolved.bindings[0].binding;
        let driver = ppg.driver.as_ref().expect("sensor driver must be pinned");
        assert_eq!(driver.driver_id, "example.mock.sensor");
        assert_eq!(driver.version, VERSION);
        assert_eq!(driver.bus_id, "spi0");
        assert!(resolved.bindings[4].binding.driver.is_none());
        assert_eq!(
            resolved.bindings[4].binding.transport_kind,
            Some(TransportKind::Ble)
        );
        assert_eq!(
            resolved.bindings[5].binding.transport_kind,
            Some(TransportKind::Wifi)
        );
    }

    #[test]
    fn every_cataloged_role_has_mock_or_fails_with_unsupported_adapter() {
        for role in ["ppg", "imu", "gnss", "environment", "ble", "ip"] {
            assert!(MockAdapterKind::for_role(role).is_ok());
        }
        let resolver = ProfileMockResolver::new(CATALOG);
        let result = resolver.resolve(revision_a(), &PROFILE, &APP_REQUIREMENTS, &UNKNOWN_REQUESTS);
        assert!(matches!(result, Err(ResolveError::UnsupportedAdapterRole)));
    }

    #[test]
    fn simulation_scenario_is_selected_from_profile_revision() {
        let first = SimulationScenario::for_revision(revision_a()).unwrap();
        let replay = SimulationScenario::for_revision(revision_a()).unwrap();
        let next = SimulationScenario::for_revision(revision_b()).unwrap();
        assert_eq!(first, replay);
        assert_ne!(first.scenario_id, next.scenario_id);
        assert_ne!(first.seed, next.seed);
        assert_eq!(first.evidence_scope, EvidenceScope::SoftwareSimulationOnly);
    }

    #[test]
    fn resolver_suggests_only_compatible_alternative_profiles() {
        const COMPATIBLE_ALT_HARDWARE: HardwareProfile<'static> = HardwareProfile {
            profile_id: "compatible-alt",
            ..HARDWARE
        };
        const COMPATIBLE_ALT_PROFILE: CompatibilityProfile<'static> = CompatibilityProfile {
            hardware: &COMPATIBLE_ALT_HARDWARE,
            ..PROFILE
        };
        const INCOMPATIBLE_HARDWARE: HardwareProfile<'static> = HardwareProfile {
            capabilities: CapabilitySet::EMPTY,
            profile_id: "incompatible-alt",
            ..HARDWARE
        };
        const INCOMPATIBLE_PROFILE: CompatibilityProfile<'static> = CompatibilityProfile {
            hardware: &INCOMPATIBLE_HARDWARE,
            ..PROFILE
        };
        let candidates = [
            ProfileCandidate {
                revision: revision_a(),
                compatibility_profile: &PROFILE,
                requirements: &APP_REQUIREMENTS,
                requests: &REQUESTS,
            },
            ProfileCandidate {
                revision: ProfileRevisionRef {
                    profile_id: "compatible-alt",
                    revision: 2,
                    sha256: SHA_B,
                },
                compatibility_profile: &COMPATIBLE_ALT_PROFILE,
                requirements: &APP_REQUIREMENTS,
                requests: &REQUESTS,
            },
            ProfileCandidate {
                revision: ProfileRevisionRef {
                    profile_id: "incompatible-alt",
                    revision: 3,
                    sha256: SHA_C,
                },
                compatibility_profile: &INCOMPATIBLE_PROFILE,
                requirements: &APP_REQUIREMENTS,
                requests: &REQUESTS,
            },
        ];
        let suggestions = ProfileMockResolver::new(CATALOG)
            .suggest_compatible_alternatives("fixture-profile", &candidates);
        assert_eq!(suggestions.len(), 1);
        assert_eq!(suggestions[0].profile_id, "compatible-alt");
        assert_eq!(suggestions[0].revision, 2);
    }

    #[test]
    fn mock_bindings_never_load_or_execute_arbitrary_code() {
        assert_eq!(MockAdapterKind::ALL.len(), 6);
        for kind in MockAdapterKind::ALL {
            assert!(!kind.adapter_id().is_empty());
            assert_eq!(kind.adapter_version(), VERSION);
        }
    }

    #[test]
    fn simulated_bindings_cannot_promote_physical_evidence() {
        let resolver = ProfileMockResolver::new(CATALOG);
        let mut resolved = resolver
            .resolve(revision_a(), &PROFILE, &APP_REQUIREMENTS, &REQUESTS)
            .expect("fixture profile should resolve");

        for binding in &mut resolved.bindings {
            assert_eq!(
                binding.adapter.evidence_scope(),
                EvidenceScope::SoftwareSimulationOnly
            );
            assert!(!binding.binding.physical_hil_eligible);
            match &mut binding.adapter {
                MockAdapter::Ppg(adapter) => {
                    assert!(matches!(adapter.read(), SampleRead::Sample(_)));
                }
                MockAdapter::Imu(adapter) => {
                    assert!(matches!(adapter.read(), SampleRead::Sample(_)));
                }
                MockAdapter::Gnss(adapter) => {
                    let estimate = adapter.estimate(UtcTimestampMicros(1));
                    assert_eq!(estimate.evidence_class, EvidenceClass::Simulated);
                    assert_eq!(estimate.source, LocationSource::Gnss);
                    assert!(estimate.validate().is_ok());
                }
                MockAdapter::Environment(adapter) => {
                    assert!(matches!(adapter.read(), SampleRead::Sample(_)));
                }
                MockAdapter::Ble(adapter) => {
                    assert_eq!(
                        adapter.status().evidence_scope,
                        EvidenceScope::SoftwareSimulationOnly
                    );
                }
                MockAdapter::Ip(adapter) => {
                    assert_eq!(adapter.protocol(), IpProtocol::Udp);
                    assert_eq!(
                        adapter.status().evidence_scope,
                        EvidenceScope::SoftwareSimulationOnly
                    );
                }
            }
        }
    }
}
