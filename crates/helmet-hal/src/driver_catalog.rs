//! Version-pinned, metadata-only driver catalog and deterministic discovery.
//!
//! Catalog resolution never loads or executes driver code. It selects one exact
//! manifest version against declared profile, bus, firmware, toolchain,
//! licensing, dependency, and conformance constraints.

use super::compatibility::{CompatibilityProfile, Interface};
use super::{CapabilitySet, PlatformCapability};

/// Numeric semantic version used for exact driver and compatibility pins.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub struct DriverVersion {
    /// Major version component.
    pub major: u16,
    /// Minor version component.
    pub minor: u16,
    /// Patch version component.
    pub patch: u16,
}

impl DriverVersion {
    /// Construct a stable three-component version.
    pub const fn new(major: u16, minor: u16, patch: u16) -> Self {
        Self {
            major,
            minor,
            patch,
        }
    }
}

/// Inclusive lower and upper semantic-version bounds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct VersionRange {
    /// Lowest accepted version, inclusive.
    pub minimum: DriverVersion,
    /// Highest accepted version, inclusive.
    pub maximum: DriverVersion,
}

impl VersionRange {
    /// Return whether a version is inside this inclusive range.
    pub const fn contains(self, version: DriverVersion) -> bool {
        let at_or_above_minimum = version.major > self.minimum.major
            || (version.major == self.minimum.major
                && (version.minor > self.minimum.minor
                    || (version.minor == self.minimum.minor
                        && version.patch >= self.minimum.patch)));
        let at_or_below_maximum = version.major < self.maximum.major
            || (version.major == self.maximum.major
                && (version.minor < self.maximum.minor
                    || (version.minor == self.maximum.minor
                        && version.patch <= self.maximum.patch)));
        at_or_above_minimum && at_or_below_maximum
    }
}

/// Inclusive hardware-profile schema version range.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProfileSchemaRange {
    /// Lowest accepted schema version.
    pub minimum: u16,
    /// Highest accepted schema version.
    pub maximum: u16,
}

impl ProfileSchemaRange {
    /// Return whether a profile schema version is supported.
    pub const fn contains(self, version: u16) -> bool {
        version >= self.minimum && version <= self.maximum
    }
}

/// Evidence level declared by a driver manifest.
///
/// These levels describe software conformance only; none establishes physical,
/// clinical, or production readiness.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum DriverConformance {
    /// No conformance evidence has been recorded.
    Unverified,
    /// The driver implements the versioned project interface contract.
    InterfaceContract,
    /// Host tests and deterministic fault fixtures have passed.
    HostTested,
    /// The exact target build and target-side software checks have passed.
    TargetTested,
}

/// Firmware image metadata included in a driver manifest.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FirmwareBlob {
    /// Stable image name.
    pub name: &'static str,
    /// Lowercase hexadecimal SHA-256 digest.
    pub sha256: &'static str,
    /// SPDX license identifier for this image.
    pub license_spdx: &'static str,
    /// Whether redistribution of this image is permitted.
    pub redistribution_allowed: bool,
}

/// Exact version pin for another catalog entry required by this driver.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DriverDependency {
    /// Exact dependency driver identifier.
    pub driver_id: &'static str,
    /// Exact dependency version; no range or latest fallback is allowed.
    pub version: DriverVersion,
}

/// Immutable metadata for one driver release.
///
/// This descriptor contains no function pointers, executable bytes, dynamic
/// library names, or activation hooks.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DriverManifest {
    /// Stable reverse-domain or repository-local driver identifier.
    pub driver_id: &'static str,
    /// Exact release version.
    pub version: DriverVersion,
    /// Driver publisher or maintainer.
    pub vendor: &'static str,
    /// Supported component or device model.
    pub model: &'static str,
    /// Canonical source repository or release URL.
    pub source_url: &'static str,
    /// Immutable source revision, commit, or release digest.
    pub source_revision: &'static str,
    /// Device roles implemented by this driver.
    pub supported_roles: &'static [&'static str],
    /// Physical/logical interfaces the driver can use.
    pub supported_interfaces: &'static [Interface],
    /// Platform capabilities required by this driver.
    pub required_capabilities: CapabilitySet,
    /// Minimum bus frequency required, when frequency is relevant.
    pub minimum_bus_frequency_hz: Option<u32>,
    /// Supported profile schema versions.
    pub profile_schema: ProfileSchemaRange,
    /// Supported firmware version range.
    pub firmware_compatibility: VersionRange,
    /// Supported Rust toolchain version range.
    pub toolchain_compatibility: VersionRange,
    /// SPDX license identifier for the driver source.
    pub license_spdx: &'static str,
    /// Firmware blobs, if the driver release distributes any.
    pub firmware_blobs: &'static [FirmwareBlob],
    /// Whether the driver source may be redistributed.
    pub source_redistribution_allowed: bool,
    /// Whether firmware images may be redistributed as a package.
    pub firmware_redistribution_allowed: bool,
    /// Exact pinned driver dependencies.
    pub dependencies: &'static [DriverDependency],
    /// Declared software conformance level.
    pub conformance: DriverConformance,
    /// Explicit known limitations; an empty list means none are recorded.
    pub known_limitations: &'static [&'static str],
}

/// Built-in software catalog shipped with the native resolver.
///
/// These entries advertise reviewed host-tested driver crates and their
/// immutable source revision. They do not imply that a profile, firmware image,
/// physical assembly, calibration, or HIL result exists.
pub const BUILTIN_DRIVER_CATALOG: &[DriverManifest] = &[
    DriverManifest {
        driver_id: "adi.max86141.ppg",
        version: DriverVersion::new(0, 1, 0),
        vendor: "Analog Devices",
        model: "MAX86141",
        source_url: "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/31d18acc59ffd8c06dc5d198f17e54b7e9e9d566/crates/helmet-drivers-ppg-max86141",
        source_revision: "31d18acc59ffd8c06dc5d198f17e54b7e9e9d566",
        supported_roles: &["ppg"],
        supported_interfaces: &[Interface::Spi],
        required_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Spi),
        minimum_bus_frequency_hz: None,
        profile_schema: ProfileSchemaRange { minimum: 1, maximum: 1 },
        firmware_compatibility: VersionRange {
            minimum: DriverVersion::new(0, 1, 0),
            maximum: DriverVersion::new(0, 1, 0),
        },
        toolchain_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 83, 0),
            maximum: DriverVersion::new(1, 88, 0),
        },
        license_spdx: "MPL-2.0",
        firmware_blobs: &[],
        source_redistribution_allowed: true,
        firmware_redistribution_allowed: true,
        dependencies: &[],
        conformance: DriverConformance::HostTested,
        known_limitations: &[
            "No selected board, pin map, optical stack, sample rate, LED current, or calibration.",
            "Host conformance and target compilation do not establish physical or HIL support.",
            "The caller must supply every optical configuration value; no defaults are provided.",
        ],
    },
    DriverManifest {
        driver_id: "bosch.bme280.environment",
        version: DriverVersion::new(0, 1, 0),
        vendor: "Bosch Sensortec",
        model: "BME280",
        source_url: "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/7aee2f756f83abc26680f6b7980fbf9e4689b3df/crates/helmet-drivers-env-bme280",
        source_revision: "7aee2f756f83abc26680f6b7980fbf9e4689b3df",
        supported_roles: &["environmental"],
        supported_interfaces: &[Interface::I2c, Interface::Spi],
        required_capabilities: CapabilitySet::EMPTY,
        minimum_bus_frequency_hz: None,
        profile_schema: ProfileSchemaRange { minimum: 1, maximum: 1 },
        firmware_compatibility: VersionRange {
            minimum: DriverVersion::new(0, 1, 0),
            maximum: DriverVersion::new(0, 1, 0),
        },
        toolchain_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 83, 0),
            maximum: DriverVersion::new(1, 88, 0),
        },
        license_spdx: "MPL-2.0",
        firmware_blobs: &[],
        source_redistribution_allowed: true,
        firmware_redistribution_allowed: true,
        dependencies: &[],
        conformance: DriverConformance::HostTested,
        known_limitations: &[
            "Host-tested register adapter only; no target BSP, pin map, supply rail, or physical assembly is selected.",
            "Samples preserve raw ADC counts and calibration identity; no compensation, altitude, weather, or physiological values are derived.",
            "Forced mode only; normal-mode cadence, standby scheduling, and IIR filtering are not implemented.",
            "Four-wire SPI mode 0/3 is supported; three-wire SPI is not implemented.",
            "Interface selection is latched at power-on: I2C requires CSB held at VDDIO and a non-floating SDO address strap; selecting SPI disables I2C until power-on reset.",
            "The BSP must not drive interface pins high while VDDIO is off; VDD and VDDIO rails and sequencing must be profile-verified.",
            "BME280 identity is required; BMP280 and other related parts are rejected.",
            "Host conformance does not establish target build, simulator, electrical, or physical HIL support.",
        ],
    },
    DriverManifest {
        driver_id: "bosch.bme680.environment",
        version: DriverVersion::new(0, 1, 0),
        vendor: "Bosch Sensortec",
        model: "BME680",
        source_url: "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/b9e3646ac883dc185683a9fc02da47739054d425/crates/helmet-drivers-env-bme680",
        source_revision: "b9e3646ac883dc185683a9fc02da47739054d425",
        supported_roles: &["environmental"],
        supported_interfaces: &[Interface::I2c, Interface::Spi],
        required_capabilities: CapabilitySet::EMPTY,
        minimum_bus_frequency_hz: None,
        profile_schema: ProfileSchemaRange { minimum: 1, maximum: 1 },
        firmware_compatibility: VersionRange {
            minimum: DriverVersion::new(0, 1, 0),
            maximum: DriverVersion::new(0, 1, 0),
        },
        toolchain_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 83, 0),
            maximum: DriverVersion::new(1, 88, 0),
        },
        license_spdx: "MPL-2.0",
        firmware_blobs: &[],
        source_redistribution_allowed: true,
        firmware_redistribution_allowed: true,
        dependencies: &[],
        conformance: DriverConformance::InterfaceContract,
        known_limitations: &[
            "BME680 low-gas variant only (chip ID 0x61, variant ID 0x00); BME688/high-gas variants are rejected.",
            "Samples preserve raw ADC channels and all 42 factory calibration bytes; no compensated values or gas calibration accuracy is claimed.",
            "Gas resistance is usable only when the sensor reports gas-valid and heater-stable; the caller must supply heater configuration.",
            "Four-wire SPI mode 0/3 only; three-wire SPI is unsupported. I2C uses address 0x76 or 0x77 and power-on CSB/SDO interface selection.",
            "Forced mode only; normal-mode cadence, standby scheduling, and IIR filtering are not implemented.",
            "No BSEC, IAQ, VOC, air-quality, health, or safety inference is provided.",
            "Host conformance and simulator fixtures do not establish target firmware, board wiring, supply rails, physical support, calibration accuracy, or HIL.",
            "No board or BME680 physical population is selected; physical status remains UNVERIFIED.",
        ],
    },
    DriverManifest {
        driver_id: "invensense.mpu6050.imu",
        version: DriverVersion::new(0, 1, 0),
        vendor: "TDK InvenSense",
        model: "MPU-6050",
        source_url: "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/fed5aea3b9cee2cf63ffba55e8410bdc6b501388/crates/helmet-drivers-imu-mpu6050",
        source_revision: "fed5aea3b9cee2cf63ffba55e8410bdc6b501388",
        supported_roles: &["imu"],
        supported_interfaces: &[Interface::I2c],
        required_capabilities: CapabilitySet::EMPTY,
        minimum_bus_frequency_hz: Some(100_000),
        profile_schema: ProfileSchemaRange { minimum: 1, maximum: 1 },
        firmware_compatibility: VersionRange {
            minimum: DriverVersion::new(0, 1, 0),
            maximum: DriverVersion::new(0, 1, 0),
        },
        toolchain_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 83, 0),
            maximum: DriverVersion::new(1, 88, 0),
        },
        license_spdx: "MPL-2.0",
        firmware_blobs: &[],
        source_redistribution_allowed: true,
        firmware_redistribution_allowed: true,
        dependencies: &[],
        conformance: DriverConformance::InterfaceContract,
        known_limitations: &[
            "MPU-6050 I2C interface only; MPU-6000 SPI capability is not attributed to this part.",
            "Raw signed counts only; no orientation, fall classification, or physiological inference.",
            "No board, pin map, supply rail, mounting transform, or calibration is selected.",
            "Host tests do not establish target firmware inclusion, electrical compatibility, physical support, or HIL.",
            "The manufacturer marks MPU-6050 obsolete; the listed alternate is not asserted interchangeable.",
        ],
    },
    DriverManifest {
        driver_id: "tdk.icm42686.imu",
        version: DriverVersion::new(0, 1, 0),
        vendor: "TDK InvenSense",
        model: "ICM-42686-P",
        source_url: "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/31d18acc59ffd8c06dc5d198f17e54b7e9e9d566/crates/helmet-drivers-imu-icm42686",
        source_revision: "31d18acc59ffd8c06dc5d198f17e54b7e9e9d566",
        supported_roles: &["imu"],
        supported_interfaces: &[Interface::I2c, Interface::Spi],
        required_capabilities: CapabilitySet::EMPTY,
        minimum_bus_frequency_hz: None,
        profile_schema: ProfileSchemaRange { minimum: 1, maximum: 1 },
        firmware_compatibility: VersionRange {
            minimum: DriverVersion::new(0, 1, 0),
            maximum: DriverVersion::new(0, 1, 0),
        },
        toolchain_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 83, 0),
            maximum: DriverVersion::new(1, 88, 0),
        },
        license_spdx: "MPL-2.0",
        firmware_blobs: &[],
        source_redistribution_allowed: true,
        firmware_redistribution_allowed: true,
        dependencies: &[],
        conformance: DriverConformance::HostTested,
        known_limitations: &[
            "No selected board, bus routing, sample rate, mounting transform, or calibration.",
            "Host conformance and target compilation do not establish physical or HIL support.",
            "The catalog entry advertises raw IMU acquisition only, not orientation or fall classification.",
        ],
    },
    DriverManifest {
        driver_id: "ublox.max-m10s.gnss",
        version: DriverVersion::new(0, 1, 0),
        vendor: "u-blox",
        model: "MAX-M10S-00B-01 / EVK-M101-00-02",
        source_url: "https://github.com/mojtaba-arvin/health-monitoring-helmet/tree/431444c060ecd8c96aed50f2245fe431245e2645/crates/helmet-drivers-gnss-ublox-m10",
        source_revision: "431444c060ecd8c96aed50f2245fe431245e2645",
        supported_roles: &["gnss"],
        supported_interfaces: &[Interface::Uart],
        required_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Uart),
        minimum_bus_frequency_hz: None,
        profile_schema: ProfileSchemaRange { minimum: 1, maximum: 1 },
        firmware_compatibility: VersionRange {
            minimum: DriverVersion::new(5, 10, 0),
            maximum: DriverVersion::new(5, 10, 0),
        },
        toolchain_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 83, 0),
            maximum: DriverVersion::new(1, 88, 0),
        },
        license_spdx: "MPL-2.0",
        firmware_blobs: &[],
        source_redistribution_allowed: true,
        firmware_redistribution_allowed: true,
        dependencies: &[],
        conformance: DriverConformance::Unverified,
        known_limitations: &[
            "Reference module and EVK-M101 tuple only; no target BSP, pin map, antenna, RF, or physical assembly is selected.",
            "The EVK-M101 UART profile is 38400 baud; the bare module data-sheet default is 9600 baud.",
            "UBX-NAV-PVT output is not enabled by default on the EVK; binary parsing is fixture-tested and requires receiver configuration before live use.",
            "Host conformance does not establish target build, simulator, electrical, physical, calibration, or HIL support.",
        ],
    },

];
/// Exact query used to resolve one driver release against a hardware profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DriverQuery<'query> {
    /// Exact driver identifier; no wildcard matching is supported.
    pub driver_id: &'query str,
    /// Exact driver release requested.
    pub version: DriverVersion,
    /// Device role the driver must implement.
    pub device_role: &'query str,
    /// Required bus interface.
    pub interface: Interface,
    /// Profile schema version selected by the application.
    pub profile_schema_version: u16,
    /// Firmware version used by the target application.
    pub firmware_version: DriverVersion,
    /// Rust toolchain version used by the target application.
    pub rust_toolchain_version: DriverVersion,
    /// Minimum software conformance level required by the application.
    pub minimum_conformance: DriverConformance,
    /// Whether every distributed artifact must permit redistribution.
    pub require_redistributable: bool,
}

/// One exact driver release selected for one compatible bus.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DriverResolution<'catalog, 'profile> {
    /// Exact immutable manifest selected by the resolver.
    pub manifest: &'catalog DriverManifest,
    /// Compatible bus identifier selected in profile declaration order.
    pub bus_id: &'profile str,
}

/// Stable error returned when a driver cannot be resolved.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DriverResolutionError {
    /// A manifest omits required metadata or declares an invalid range/digest.
    InvalidManifest,
    /// Catalog entries are not sorted by identifier and version.
    CatalogNotSorted,
    /// The same driver identifier and version appear more than once.
    DuplicateManifest,
    /// No manifest exists for the requested driver identifier.
    DriverNotFound,
    /// The driver exists, but the exact requested version is absent.
    VersionNotFound,
    /// The manifest does not implement the requested device role.
    UnsupportedRole,
    /// The manifest does not support the requested interface.
    UnsupportedInterface,
    /// The selected profile schema is outside the manifest's supported range.
    ProfileSchemaIncompatible,
    /// The target firmware version is outside the manifest's supported range.
    FirmwareIncompatible,
    /// The Rust toolchain version is outside the manifest's supported range.
    ToolchainIncompatible,
    /// A required platform capability is absent from the profile.
    MissingRequiredCapability,
    /// No profile bus exposes the requested interface.
    BusUnavailable,
    /// A matching bus exists, but its maximum frequency is unknown.
    BusFrequencyUnknown,
    /// Matching buses exist, but none meet the required minimum frequency.
    BusFrequencyInsufficient,
    /// An exact dependency declared by the manifest is absent from the catalog.
    MissingDependency,
    /// A dependency identifier exists, but the exact pinned version is absent.
    DependencyVersionMismatch,
    /// The manifest's conformance level is below the requested minimum.
    ConformanceInsufficient,
    /// The source or a firmware blob disallows required redistribution.
    RedistributionRestricted,
}

/// Borrowed, immutable view of an ordered driver manifest catalog.
#[derive(Clone, Copy, Debug)]
pub struct DriverCatalog<'a> {
    manifests: &'a [DriverManifest],
}

impl<'a> DriverCatalog<'a> {
    /// Construct a catalog view without allocating or copying manifest data.
    pub const fn new(manifests: &'a [DriverManifest]) -> Self {
        Self { manifests }
    }

    /// Validate deterministic catalog ordering and exact-version uniqueness.
    pub fn validate(&self) -> Result<(), DriverResolutionError> {
        for manifest in self.manifests {
            if manifest.driver_id.is_empty()
                || manifest.vendor.is_empty()
                || manifest.model.is_empty()
                || manifest.source_url.is_empty()
                || manifest.source_revision.is_empty()
                || manifest.supported_roles.is_empty()
                || manifest.supported_interfaces.is_empty()
                || manifest.license_spdx.is_empty()
                || manifest.profile_schema.minimum > manifest.profile_schema.maximum
                || manifest.firmware_compatibility.minimum > manifest.firmware_compatibility.maximum
                || manifest.toolchain_compatibility.minimum
                    > manifest.toolchain_compatibility.maximum
                || manifest.minimum_bus_frequency_hz == Some(0)
                || manifest.firmware_blobs.iter().any(|blob| {
                    blob.name.is_empty()
                        || blob.license_spdx.is_empty()
                        || !is_lowercase_sha256(blob.sha256)
                })
            {
                return Err(DriverResolutionError::InvalidManifest);
            }
        }
        for index in 1..self.manifests.len() {
            let previous = &self.manifests[index - 1];
            let current = &self.manifests[index];
            if previous.driver_id > current.driver_id {
                return Err(DriverResolutionError::CatalogNotSorted);
            }
            if previous.driver_id == current.driver_id {
                if previous.version == current.version {
                    return Err(DriverResolutionError::DuplicateManifest);
                }
                if previous.version > current.version {
                    return Err(DriverResolutionError::CatalogNotSorted);
                }
            }
        }
        Ok(())
    }

    /// Resolve one exact manifest against a declared hardware profile.
    ///
    /// The catalog must be sorted by driver identifier and ascending version.
    /// No latest-version fallback, dynamic loading, or code activation occurs.
    pub fn resolve<'profile>(
        &self,
        query: &DriverQuery<'_>,
        profile: &CompatibilityProfile<'profile>,
    ) -> Result<DriverResolution<'a, 'profile>, DriverResolutionError> {
        self.validate()?;

        let Some(manifest) = self.manifests.iter().find(|candidate| {
            candidate.driver_id == query.driver_id && candidate.version == query.version
        }) else {
            return if self
                .manifests
                .iter()
                .any(|candidate| candidate.driver_id == query.driver_id)
            {
                Err(DriverResolutionError::VersionNotFound)
            } else {
                Err(DriverResolutionError::DriverNotFound)
            };
        };

        if !manifest.supported_roles.contains(&query.device_role) {
            return Err(DriverResolutionError::UnsupportedRole);
        }
        if !manifest.supported_interfaces.contains(&query.interface) {
            return Err(DriverResolutionError::UnsupportedInterface);
        }
        if query.profile_schema_version != profile.hardware.schema_version
            || !manifest
                .profile_schema
                .contains(query.profile_schema_version)
        {
            return Err(DriverResolutionError::ProfileSchemaIncompatible);
        }
        if !manifest
            .firmware_compatibility
            .contains(query.firmware_version)
        {
            return Err(DriverResolutionError::FirmwareIncompatible);
        }
        if !manifest
            .toolchain_compatibility
            .contains(query.rust_toolchain_version)
        {
            return Err(DriverResolutionError::ToolchainIncompatible);
        }
        if manifest.conformance < query.minimum_conformance {
            return Err(DriverResolutionError::ConformanceInsufficient);
        }
        if query.require_redistributable
            && (!manifest.source_redistribution_allowed
                || !manifest.firmware_redistribution_allowed
                || manifest
                    .firmware_blobs
                    .iter()
                    .any(|blob| !blob.redistribution_allowed))
        {
            return Err(DriverResolutionError::RedistributionRestricted);
        }
        if !profile
            .hardware
            .capabilities
            .contains(manifest.required_capabilities)
        {
            return Err(DriverResolutionError::MissingRequiredCapability);
        }

        for dependency in manifest.dependencies {
            if !self
                .manifests
                .iter()
                .any(|candidate| candidate.driver_id == dependency.driver_id)
            {
                return Err(DriverResolutionError::MissingDependency);
            }
            if !self.manifests.iter().any(|candidate| {
                candidate.driver_id == dependency.driver_id
                    && candidate.version == dependency.version
            }) {
                return Err(DriverResolutionError::DependencyVersionMismatch);
            }
        }

        let mut saw_matching_interface = false;
        let mut saw_unknown_frequency = false;
        for bus in profile.buses {
            if bus.interface != query.interface {
                continue;
            }
            saw_matching_interface = true;
            if let Some(minimum) = manifest.minimum_bus_frequency_hz {
                match bus.max_frequency_hz {
                    Some(available) if available >= minimum => {
                        return Ok(DriverResolution {
                            manifest,
                            bus_id: bus.id,
                        });
                    }
                    Some(_) => {}
                    None => saw_unknown_frequency = true,
                }
            } else {
                return Ok(DriverResolution {
                    manifest,
                    bus_id: bus.id,
                });
            }
        }

        if !saw_matching_interface {
            Err(DriverResolutionError::BusUnavailable)
        } else if saw_unknown_frequency {
            Err(DriverResolutionError::BusFrequencyUnknown)
        } else {
            Err(DriverResolutionError::BusFrequencyInsufficient)
        }
    }
}

fn is_lowercase_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

#[cfg(test)]
mod tests {
    use super::super::compatibility::{BusDescriptor, CompatibilityProfile};
    use super::super::{
        ComponentIdentity, HardwareProfile, PlatformCapability, HARDWARE_PROFILE_SCHEMA_VERSION,
    };
    use super::*;

    const HARDWARE: HardwareProfile<'static> = HardwareProfile {
        schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
        profile_id: "catalog-test-profile",
        board: ComponentIdentity {
            vendor: "Example",
            model: "Reference Board",
            revision: None,
        },
        processor: ComponentIdentity {
            vendor: "Example",
            model: "Reference MCU",
            revision: None,
        },
        capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Spi),
        devices: &[],
    };

    const BUSES: [BusDescriptor<'static>; 1] = [BusDescriptor {
        id: "spi1",
        interface: Interface::Spi,
        max_frequency_hz: Some(8_000_000),
    }];

    const PROFILE: CompatibilityProfile<'static> = CompatibilityProfile {
        hardware: &HARDWARE,
        buses: &BUSES,
        pins: &[],
        clocks: &[],
        rails: &[],
        resources: None,
    };

    const BLOB: FirmwareBlob = FirmwareBlob {
        name: "example-firmware",
        sha256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        license_spdx: "Apache-2.0",
        redistribution_allowed: true,
    };

    const RESTRICTED_BLOB: [FirmwareBlob; 1] = [FirmwareBlob {
        redistribution_allowed: false,
        ..BLOB
    }];

    const INVALID_BLOB: [FirmwareBlob; 1] = [FirmwareBlob {
        sha256: "not-a-digest",
        ..BLOB
    }];

    const PINNED_DEPENDENCIES: [DriverDependency; 1] = [DriverDependency {
        driver_id: "example.vendor.bus",
        version: DriverVersion::new(1, 0, 0),
    }];

    const MANIFEST_V1: DriverManifest = DriverManifest {
        driver_id: "example.vendor.ppg",
        version: DriverVersion::new(1, 0, 0),
        vendor: "Example Vendor",
        model: "Example PPG",
        source_url: "https://example.invalid/driver",
        source_revision: "commit-unverified",
        supported_roles: &["ppg"],
        supported_interfaces: &[Interface::Spi],
        required_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::Spi),
        minimum_bus_frequency_hz: Some(4_000_000),
        profile_schema: ProfileSchemaRange {
            minimum: 1,
            maximum: 1,
        },
        firmware_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 0, 0),
            maximum: DriverVersion::new(1, 5, 0),
        },
        toolchain_compatibility: VersionRange {
            minimum: DriverVersion::new(1, 83, 0),
            maximum: DriverVersion::new(1, 89, 0),
        },
        license_spdx: "Apache-2.0",
        firmware_blobs: &[BLOB],
        source_redistribution_allowed: true,
        firmware_redistribution_allowed: true,
        dependencies: &[],
        conformance: DriverConformance::InterfaceContract,
        known_limitations: &["Example fixture only; not a supported production driver."],
    };

    const MANIFEST_V2: DriverManifest = DriverManifest {
        version: DriverVersion::new(1, 1, 0),
        ..MANIFEST_V1
    };

    const MANIFESTS: [DriverManifest; 2] = [MANIFEST_V1, MANIFEST_V2];
    const CATALOG: DriverCatalog<'static> = DriverCatalog::new(&MANIFESTS);

    const QUERY: DriverQuery<'static> = DriverQuery {
        driver_id: "example.vendor.ppg",
        version: DriverVersion::new(1, 0, 0),
        device_role: "ppg",
        interface: Interface::Spi,
        profile_schema_version: 1,
        firmware_version: DriverVersion::new(1, 2, 0),
        rust_toolchain_version: DriverVersion::new(1, 83, 0),
        minimum_conformance: DriverConformance::InterfaceContract,
        require_redistributable: true,
    };

    #[test]
    fn built_in_catalog_marks_unverified_candidates_without_promoting_them() {
        let catalog = DriverCatalog::new(BUILTIN_DRIVER_CATALOG);
        assert_eq!(BUILTIN_DRIVER_CATALOG.len(), 6);
        assert_eq!(BUILTIN_DRIVER_CATALOG[0].driver_id, "adi.max86141.ppg");
        assert_eq!(
            BUILTIN_DRIVER_CATALOG[1].driver_id,
            "bosch.bme280.environment"
        );
        assert_eq!(
            BUILTIN_DRIVER_CATALOG[2].driver_id,
            "bosch.bme680.environment"
        );
        assert_eq!(
            BUILTIN_DRIVER_CATALOG[3].driver_id,
            "invensense.mpu6050.imu"
        );
        assert_eq!(BUILTIN_DRIVER_CATALOG[4].driver_id, "tdk.icm42686.imu");
        assert_eq!(BUILTIN_DRIVER_CATALOG[5].driver_id, "ublox.max-m10s.gnss");
        for index in [0, 1, 4] {
            assert_eq!(
                BUILTIN_DRIVER_CATALOG[index].conformance,
                DriverConformance::HostTested
            );
        }
        assert_eq!(
            BUILTIN_DRIVER_CATALOG[2].conformance,
            DriverConformance::InterfaceContract
        );
        assert_eq!(
            BUILTIN_DRIVER_CATALOG[3].conformance,
            DriverConformance::InterfaceContract
        );
        assert!(BUILTIN_DRIVER_CATALOG[3]
            .known_limitations
            .iter()
            .any(|limitation| limitation.contains("MPU-6050 I2C interface only")));
        assert!(BUILTIN_DRIVER_CATALOG[2]
            .known_limitations
            .iter()
            .any(|limitation| limitation.contains("physical status remains UNVERIFIED")));
        assert_eq!(
            BUILTIN_DRIVER_CATALOG[5].conformance,
            DriverConformance::Unverified
        );
        assert!(catalog.validate().is_ok());
    }

    #[test]
    fn built_in_driver_resolution_is_exact_and_fail_closed() {
        let catalog = DriverCatalog::new(BUILTIN_DRIVER_CATALOG);
        let query = DriverQuery {
            driver_id: "adi.max86141.ppg",
            version: DriverVersion::new(0, 1, 0),
            device_role: "ppg",
            interface: Interface::Spi,
            profile_schema_version: 1,
            firmware_version: DriverVersion::new(0, 1, 0),
            rust_toolchain_version: DriverVersion::new(1, 88, 0),
            minimum_conformance: DriverConformance::HostTested,
            require_redistributable: true,
        };
        let resolved = catalog.resolve(&query, &PROFILE).unwrap();
        assert_eq!(resolved.manifest.driver_id, "adi.max86141.ppg");
        assert_eq!(resolved.bus_id, "spi1");

        let wrong_version = DriverQuery {
            version: DriverVersion::new(0, 1, 1),
            ..query
        };
        assert_eq!(
            catalog.resolve(&wrong_version, &PROFILE),
            Err(DriverResolutionError::VersionNotFound)
        );

        let unsupported_conformance = DriverQuery {
            minimum_conformance: DriverConformance::TargetTested,
            ..query
        };
        assert_eq!(
            catalog.resolve(&unsupported_conformance, &PROFILE),
            Err(DriverResolutionError::ConformanceInsufficient)
        );
    }

    #[test]
    fn version_ranges_are_inclusive_and_enforce_both_bounds() {
        let range = VersionRange {
            minimum: DriverVersion::new(1, 0, 0),
            maximum: DriverVersion::new(1, 5, 0),
        };
        assert!(range.contains(DriverVersion::new(1, 0, 0)));
        assert!(range.contains(DriverVersion::new(1, 5, 0)));
        assert!(!range.contains(DriverVersion::new(0, 9, 9)));
        assert!(!range.contains(DriverVersion::new(1, 6, 0)));
        assert!(!range.contains(DriverVersion::new(2, 0, 0)));
    }

    #[test]
    fn exact_version_is_selected_without_latest_fallback() {
        let result = CATALOG.resolve(&QUERY, &PROFILE).unwrap();
        assert_eq!(result.manifest.version, DriverVersion::new(1, 0, 0));
        assert_eq!(result.bus_id, "spi1");

        let repeated = CATALOG.resolve(&QUERY, &PROFILE).unwrap();
        assert_eq!(result, repeated);

        let unpinned = DriverQuery {
            version: DriverVersion::new(1, 2, 0),
            ..QUERY
        };
        assert_eq!(
            CATALOG.resolve(&unpinned, &PROFILE),
            Err(DriverResolutionError::VersionNotFound)
        );
    }

    #[test]
    fn catalog_order_and_duplicate_entries_are_rejected() {
        let reversed = [MANIFEST_V2, MANIFEST_V1];
        assert_eq!(
            DriverCatalog::new(&reversed).validate(),
            Err(DriverResolutionError::CatalogNotSorted)
        );

        let duplicate = [MANIFEST_V1, MANIFEST_V1];
        assert_eq!(
            DriverCatalog::new(&duplicate).validate(),
            Err(DriverResolutionError::DuplicateManifest)
        );
    }

    #[test]
    fn incompatible_profile_capabilities_fail_closed() {
        let no_capabilities = HardwareProfile {
            capabilities: CapabilitySet::EMPTY,
            ..HARDWARE
        };
        let profile = CompatibilityProfile {
            hardware: &no_capabilities,
            ..PROFILE
        };
        assert_eq!(
            CATALOG.resolve(&QUERY, &profile),
            Err(DriverResolutionError::MissingRequiredCapability)
        );
    }

    #[test]
    fn unsupported_role_interface_and_schema_are_rejected() {
        let wrong_role = DriverQuery {
            device_role: "imu",
            ..QUERY
        };
        assert_eq!(
            CATALOG.resolve(&wrong_role, &PROFILE),
            Err(DriverResolutionError::UnsupportedRole)
        );

        let wrong_interface = DriverQuery {
            interface: Interface::I2c,
            ..QUERY
        };
        assert_eq!(
            CATALOG.resolve(&wrong_interface, &PROFILE),
            Err(DriverResolutionError::UnsupportedInterface)
        );

        let wrong_schema = DriverQuery {
            profile_schema_version: 2,
            ..QUERY
        };
        assert_eq!(
            CATALOG.resolve(&wrong_schema, &PROFILE),
            Err(DriverResolutionError::ProfileSchemaIncompatible)
        );
    }

    #[test]
    fn bus_frequency_unknown_and_insufficient_are_not_accepted() {
        let slow_bus = [BusDescriptor {
            max_frequency_hz: Some(100_000),
            ..BUSES[0]
        }];
        let slow_profile = CompatibilityProfile {
            buses: &slow_bus,
            ..PROFILE
        };
        assert_eq!(
            CATALOG.resolve(&QUERY, &slow_profile),
            Err(DriverResolutionError::BusFrequencyInsufficient)
        );

        let unknown_bus = [BusDescriptor {
            max_frequency_hz: None,
            ..BUSES[0]
        }];
        let unknown_profile = CompatibilityProfile {
            buses: &unknown_bus,
            ..PROFILE
        };
        assert_eq!(
            CATALOG.resolve(&QUERY, &unknown_profile),
            Err(DriverResolutionError::BusFrequencyUnknown)
        );
    }

    #[test]
    fn firmware_toolchain_conformance_and_redistribution_are_enforced() {
        let wrong_firmware = DriverQuery {
            firmware_version: DriverVersion::new(2, 0, 0),
            ..QUERY
        };
        assert_eq!(
            CATALOG.resolve(&wrong_firmware, &PROFILE),
            Err(DriverResolutionError::FirmwareIncompatible)
        );

        let wrong_toolchain = DriverQuery {
            rust_toolchain_version: DriverVersion::new(1, 90, 0),
            ..QUERY
        };
        assert_eq!(
            CATALOG.resolve(&wrong_toolchain, &PROFILE),
            Err(DriverResolutionError::ToolchainIncompatible)
        );

        let higher_conformance = DriverQuery {
            minimum_conformance: DriverConformance::TargetTested,
            ..QUERY
        };
        assert_eq!(
            CATALOG.resolve(&higher_conformance, &PROFILE),
            Err(DriverResolutionError::ConformanceInsufficient)
        );

        let manifest = [DriverManifest {
            firmware_blobs: &RESTRICTED_BLOB,
            ..MANIFEST_V1
        }];
        assert_eq!(
            DriverCatalog::new(&manifest).resolve(&QUERY, &PROFILE),
            Err(DriverResolutionError::RedistributionRestricted)
        );
    }

    #[test]
    fn invalid_manifest_ranges_and_digests_are_rejected() {
        let invalid_range = DriverManifest {
            firmware_compatibility: VersionRange {
                minimum: DriverVersion::new(2, 0, 0),
                maximum: DriverVersion::new(1, 0, 0),
            },
            ..MANIFEST_V1
        };
        assert_eq!(
            DriverCatalog::new(&[invalid_range]).validate(),
            Err(DriverResolutionError::InvalidManifest)
        );

        let invalid_digest = DriverManifest {
            firmware_blobs: &INVALID_BLOB,
            ..MANIFEST_V1
        };
        assert_eq!(
            DriverCatalog::new(&[invalid_digest]).validate(),
            Err(DriverResolutionError::InvalidManifest)
        );
    }

    #[test]
    fn exact_dependencies_are_required() {
        let dependency = DriverManifest {
            driver_id: "example.vendor.bus",
            version: DriverVersion::new(2, 0, 0),
            supported_roles: &["bus"],
            supported_interfaces: &[Interface::Spi],
            required_capabilities: CapabilitySet::EMPTY,
            minimum_bus_frequency_hz: None,
            dependencies: &[],
            ..MANIFEST_V1
        };
        let dependent = DriverManifest {
            dependencies: &PINNED_DEPENDENCIES,
            ..MANIFEST_V1
        };
        let catalog = [dependency, dependent];
        assert_eq!(
            DriverCatalog::new(&catalog).resolve(&QUERY, &PROFILE),
            Err(DriverResolutionError::DependencyVersionMismatch)
        );
    }
}
