#![cfg_attr(target_arch = "arm", no_std)]
#![cfg_attr(target_arch = "arm", no_main)]

#[cfg(target_arch = "arm")]
use core::sync::atomic::{AtomicU32, Ordering};

#[cfg(target_arch = "arm")]
use embassy_executor::Spawner;
#[cfg(target_arch = "arm")]
use embassy_nrf::gpio::{Level, Output, OutputDrive};
#[cfg(target_arch = "arm")]
use embassy_time::Timer;

#[cfg(target_arch = "arm")]
use helmet_firmware::{local_alert_on, validate_selected_profile, AlertLevel, FirmwarePowerCoordinator};
#[cfg(all(target_arch = "arm", feature = "renode-sensor-test"))]
use helmet_hal::peripherals::MonotonicClock;

#[cfg(target_arch = "arm")]
use {defmt_rtt as _, panic_probe as _};

#[cfg(target_arch = "arm")]
#[path = "acquisition/mod.rs"]
mod acquisition;

#[cfg(all(target_arch = "arm", feature = "renode-sensor-test"))]
#[path = "renode_sensor.rs"]
mod renode_sensor;


#[allow(unsafe_code)]
#[used]
#[link_section = ".data.HELMET_BOOT_TICKS"]
#[no_mangle]
#[cfg(target_arch = "arm")]
pub static HELMET_BOOT_TICKS: AtomicU32 = AtomicU32::new(0);

#[cfg(target_arch = "arm")]
fn increment_boot_ticks() {
    HELMET_BOOT_TICKS.fetch_add(1, Ordering::Relaxed);
}

#[cfg(all(target_arch = "arm", feature = "renode-sensor-test"))]
#[repr(C)]
pub struct RenodeStatus {
    pub imu_samples: AtomicU32,
    pub imu_missed: AtomicU32,
    pub sensor_link: AtomicU32,
    pub alert_active: AtomicU32,
}

#[cfg(all(target_arch = "arm", feature = "renode-sensor-test"))]
#[allow(unsafe_code)]
#[used]
#[link_section = ".data.HELMET_RENODE_STATUS"]
#[no_mangle]
pub static HELMET_RENODE_STATUS: RenodeStatus = RenodeStatus {
    imu_samples: AtomicU32::new(0),
    imu_missed: AtomicU32::new(0),
    sensor_link: AtomicU32::new(0),
    alert_active: AtomicU32::new(0),
};

#[cfg(all(target_arch = "arm", feature = "renode-sensor-test"))]
use embassy_nrf::{bind_interrupts, peripherals, twim};

#[cfg(all(target_arch = "arm", feature = "renode-sensor-test"))]
bind_interrupts!(struct Irqs {
    TWISPI0 => twim::InterruptHandler<peripherals::TWISPI0>;
});

#[cfg(target_arch = "arm")]
#[embassy_executor::main]
async fn main(_spawner: Spawner) -> ! {
    validate_selected_profile().expect("Renode firmware profile must satisfy declared requirements");
    let _power_lifecycle = FirmwarePowerCoordinator::new();

    let p = embassy_nrf::init(Default::default());
    let mut led = Output::new(p.P0_13, Level::Low, OutputDrive::Standard);

    #[cfg(all(target_arch = "arm", feature = "renode-sensor-test"))]
    {
        use acquisition::{
            AcquisitionEngine, AcquisitionSample, CompletionSource, SensorRole, SensorSchedule,
        };
        use helmet_hal::peripherals::timebase::ClockDomain;
        use helmet_hal::{ImuPort, SampleRead};
        use renode_sensor::{
            make_driver, EmbassyMonotonicClock, RENODE_IMU_CONFIG,
            RENODE_IMU_CONFIGURATION_ID, RENODE_IMU_PERIOD_US,
        };

        let mut bus_config = twim::Config::default();
        bus_config.frequency = twim::Frequency::K400;
        let mut twim_buffer = [0u8; 64];
        let twim = twim::Twim::new(
            p.TWISPI0,
            Irqs,
            p.P0_04,
            p.P0_03,
            bus_config,
            &mut twim_buffer,
        );

        let mut imu = make_driver(twim).expect("Renode ICM-42686 transport configuration");
        imu.probe().expect("Renode ICM-42686 WHO_AM_I");
        imu.configure(RENODE_IMU_CONFIG)
            .expect("Renode ICM-42686 profile configuration");
        imu.start().expect("Renode ICM-42686 acquisition start");

        let clock = EmbassyMonotonicClock;
        let mut acquisition = AcquisitionEngine::<1, 8>::new();
        acquisition
            .add_sensor(
                SensorSchedule::new(
                    1,
                    SensorRole::Imu,
                    RENODE_IMU_PERIOD_US,
                    RENODE_IMU_CONFIGURATION_ID,
                    0,
                    ClockDomain::new(1_000_000, 0, 0).expect("valid Renode IMU clock domain"),
                )
                .expect("valid Renode IMU schedule"),
            )
            .expect("register Renode IMU acquisition schedule");

        let mut tick = 0u32;
        let mut recovery_backoff_ticks = 0u32;
        loop {
            increment_boot_ticks();
            recovery_backoff_ticks = recovery_backoff_ticks.saturating_sub(1);
            let due_slots = acquisition
                .due(clock.now_ticks())
                .expect("Renode acquisition scheduler");
            for due in due_slots.into_iter().flatten() {
                match imu.read() {
                    SampleRead::Sample(sample) => {
                        let source_ticks = sample.metadata.timestamp.0;
                        if acquisition
                            .complete(
                                due,
                                source_ticks,
                                CompletionSource::Polling,
                                AcquisitionSample::Imu(sample),
                            )
                            .is_ok()
                        {
                            HELMET_RENODE_STATUS.sensor_link.store(1, Ordering::Relaxed);
                        } else {
                            let _ = acquisition.mark_missed(due);
                            HELMET_RENODE_STATUS.sensor_link.store(0, Ordering::Relaxed);
                        }
                    }
                    SampleRead::Unavailable(_) => {
                        let _ = acquisition.mark_missed(due);
                        HELMET_RENODE_STATUS.sensor_link.store(0, Ordering::Relaxed);
                        // Recover latched FIFO/transport faults through the driver's
                        // documented reset/configure/start path. Missing samples
                        // remain explicit and do not trigger unnecessary resets.
                        if recovery_backoff_ticks == 0 {
                            match renode_sensor::recover_after_fault(&mut imu) {
                                Ok(true) => recovery_backoff_ticks = 5,
                                Err(_) => recovery_backoff_ticks = 25,
                                Ok(false) => {}
                            }
                        }
                    }
                }
            }

            while acquisition.pop().is_some() {}
            if let Some(stats) = acquisition.stats(1) {
                HELMET_RENODE_STATUS
                    .imu_samples
                    .store(stats.completed_samples as u32, Ordering::Relaxed);
                HELMET_RENODE_STATUS
                    .imu_missed
                    .store(stats.missed_periods as u32, Ordering::Relaxed);
            }

            // The test alert is an explicit scenario input, not a sensor-derived
            // clinical decision. It must remain active during IMU channel loss.
            let alert_active = local_alert_on(AlertLevel::Critical, tick);
            // Expose the retained alert intent independently from the
            // pulsed GPIO waveform and the unavailable sensor channel.
            HELMET_RENODE_STATUS.alert_active.store(
                u32::from(AlertLevel::Critical != AlertLevel::Clear),
                Ordering::Relaxed,
            );
            led.set_level(if alert_active { Level::High } else { Level::Low });

            tick = tick.wrapping_add(1);
            Timer::after_millis(10).await;
        }
    }

    #[cfg(not(feature = "renode-sensor-test"))]
    {
        let mut tick = 0u32;
        loop {
            increment_boot_ticks();
            let alert_active = local_alert_on(AlertLevel::Clear, tick);
            led.set_level(if alert_active { Level::High } else { Level::Low });
            tick = tick.wrapping_add(1);
            Timer::after_millis(100).await;
        }
    }
}

#[cfg(not(target_arch = "arm"))]
fn main() {}
