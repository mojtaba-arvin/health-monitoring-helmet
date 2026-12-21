from __future__ import annotations
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from sim.signals import SignalScenarioConfig, simulate_signal_scenarios
ROOT = Path(__file__).resolve().parents[1]


def build_signal_scenario(seed: int = 20261220, frame_count: int = 12, timestamp_step_us: int = 10_000) -> dict:
    frames = simulate_signal_scenarios(
        SignalScenarioConfig(
            seed=seed,
            frame_count=frame_count,
            timestamp_step_us=timestamp_step_us,
            configuration_id=7,
        )
    )
    return {
        "scenario_id": "M4-SIM-SIGNAL-MODELS",
        "seed": seed,
        "timestamp_step_us": timestamp_step_us,
        "imu_samples": [
            {
                "acceleration_counts": list(frame.imu.sample.acceleration_counts),
                "angular_rate_counts": list(frame.imu.sample.angular_rate_counts),
            }
            for frame in frames
        ],
    }

class FirmwareRenodeTests(unittest.TestCase):
    def test_seeded_signal_scenario_payload_is_bounded_and_replayable(self):
        scenario = build_signal_scenario(seed=20261220, frame_count=12)
        self.assertEqual(scenario["scenario_id"], "M4-SIM-SIGNAL-MODELS")
        self.assertEqual(scenario["seed"], 20261220)
        self.assertEqual(scenario["timestamp_step_us"], 10_000)
        self.assertEqual(len(scenario["imu_samples"]), 12)
        for sample in scenario["imu_samples"]:
            self.assertEqual(len(sample["acceleration_counts"]), 3)
            self.assertEqual(len(sample["angular_rate_counts"]), 3)
            self.assertTrue(
                all(-32768 <= value <= 32767 for value in sample["acceleration_counts"])
            )
            self.assertTrue(
                all(-32768 <= value <= 32767 for value in sample["angular_rate_counts"])
            )
        self.assertEqual(scenario, build_signal_scenario(seed=20261220, frame_count=12))

    def test_tier2_admission_handles_squash_merged_pr_provenance(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci-tier2.yml").read_text(encoding="utf-8")
        self.assertIn("merge_commit_sha", workflow)
        self.assertIn('refs/pull/{pr_number}/head', workflow)
        self.assertIn('"merge-tree", "--write-tree"', workflow)
        self.assertIn("EXPECTED_MERGE_SHA", workflow)
        self.assertNotIn('"--is-ancestor", expected_head, "origin/main"', workflow)

    def test_renode_runtime_is_version_pinned_and_checksum_verified(self) -> None:
        runner = (ROOT / "firmware" / "renode" / "run.sh").read_text(encoding="utf-8")
        self.assertIn("mcr.microsoft.com/dotnet/runtime:10.0-noble", runner)
        self.assertIn("renode-1.17.1.linux.tar.gz", runner)
        self.assertIn("https://github.com/renode/renode/releases/download/v1.17.1/renode-1.17.1.linux.tar.gz", runner)
        self.assertIn("d47db2dbdea8f1c47cd6a2b6cfe08c19939d5429fad9a7939e87280387867bbe", runner)
        self.assertIn("sha256sum --check", runner)
        self.assertNotIn("sha256sum --check --status", runner)
        self.assertIn("wget --server-response --timeout=30 --tries=3", runner)
        self.assertIn("tail -n 20 /tmp/renode-download.log", runner)
        self.assertIn("arm-none-eabi-readelf -lW", runner)
        self.assertIn("arm-none-eabi-objdump -s -j .vector_table", runner)
        self.assertIn("linked .vector_table section contains no emitted words", runner)
        self.assertIn("[[:xdigit:]]{8}", runner)
        self.assertIn('VECTOR_TABLE_RESET_ADDRESS="$(printf \'0x%08x\' "$((VECTOR_TABLE_ADDRESS + 4))")"', runner)
        self.assertIn("VECTOR_TABLE_RESET_ADDRESS", runner)
        self.assertIn("__VECTOR_TABLE_RESET_ADDRESS__", runner)
        self.assertIn("arm-none-eabi-nm -n", runner)
        self.assertIn('$NF == "__vector_table" { print "0x" $1; exit }', runner)
        self.assertIn('$1 == "LOAD" && $(NF-1) == "E"', runner)
        self.assertIn("no executable LOAD segment", runner)
        self.assertIn("linker-defined vector table address", runner)
        self.assertIn('VECTOR_TABLE_ADDRESS="$(awk', runner)
        self.assertIn("__VECTOR_TABLE_ADDRESS__", runner)
        self.assertIn("HELMET_BOOT_TICKS was not found", runner)
        self.assertIn("boot counter symbol address", runner)
        self.assertIn('$NF == "HELMET_BOOT_TICKS"', runner)
        firmware = (ROOT / "firmware" / "src" / "main.rs").read_text(encoding="utf-8")
        self.assertIn("#[used]", firmware)
        self.assertIn('#[link_section = ".data.HELMET_BOOT_TICKS"]', firmware)
        self.assertIn("#[no_mangle]", firmware)
        self.assertIn("pub static HELMET_BOOT_TICKS: AtomicU32", firmware)
        self.assertIn("downloading Renode 1.17.1", runner)
        self.assertIn("find /opt -maxdepth 4 -type f -name renode", runner)
        self.assertIn('RENODE_VERSION_OUTPUT="$("$RENODE_BIN" --version)"', runner)
        self.assertIn('grep -Fq "1.17.1"', runner)
        self.assertIn('"$RENODE_BIN" --disable-gui --console -p /tmp/helmet-nrf52840dk.resc', runner)
        self.assertNotIn("--execute", runner)
        self.assertNotIn("--disable-xwt", runner)

    def test_renode_vector_table_uses_linker_symbol_not_program_header_order(self) -> None:
        nm_output = """00000000 R __vector_table
00000101 T Reset
20000000 D HELMET_BOOT_TICKS
"""
        selector = '$NF == "__vector_table" { print "0x" $1; exit }'
        result = subprocess.run(
            ["awk", selector], input=nm_output, text=True, capture_output=True, check=True
        )
        self.assertEqual(result.stdout.strip(), "0x00000000")

    def test_renode_requires_executable_load_segment(self) -> None:
        headers = """LOAD 0x000000 0x00000000 0x00000000 0x000000b4 0x000000b4 R 0x10000
LOAD 0x0000b4 0x000200b4 0x000200b4 0x00000004 0x00000004 RW 0x10000
LOAD 0x000200 0x00000100 0x00000100 0x00002000 0x00002000 R E 0x1000
"""
        selector = '$1 == "LOAD" && $(NF-1) == "E" { found = 1 } END { exit !found }'
        result = subprocess.run(
            ["awk", selector], input=headers, text=True, capture_output=True, check=False
        )
        self.assertEqual(result.returncode, 0)
        no_code = headers.splitlines()[0] + "\n" + headers.splitlines()[1] + "\n"
        missing = subprocess.run(
            ["awk", selector], input=no_code, text=True, capture_output=True, check=False
        )
        self.assertNotEqual(missing.returncode, 0)

    def test_nrf52840_cortex_m_linker_configuration_is_present(self) -> None:
        cargo = (ROOT / "firmware" / "Cargo.toml").read_text(encoding="utf-8")
        build = (ROOT / "firmware" / "build.rs").read_text(encoding="utf-8")
        memory = (ROOT / "firmware" / "memory.x").read_text(encoding="utf-8")
        config = (ROOT / ".cargo" / "config.toml").read_text(encoding="utf-8")
        self.assertIn('build = "build.rs"', cargo)
        self.assertIn("cargo:rustc-link-search=", build)
        self.assertIn("cargo:rerun-if-changed=memory.x", build)
        self.assertIn("FLASH : ORIGIN = 0x00000000, LENGTH = 1024K", memory)
        self.assertIn("RAM : ORIGIN = 0x20000000, LENGTH = 256K", memory)
        self.assertIn('link-arg=-Tlink.x', config)
        self.assertIn('link-arg=-Tdefmt.x', config)

    def test_reused_t1_skips_trace_dependency_install(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci-pr.yml").read_text(encoding="utf-8")
        dependency_step = workflow.split("- name: Install local trace-package test dependency", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("steps.reuse.outputs.reuse != 'true'", dependency_step)

    def test_tier2_installs_trace_test_dependencies(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci-tier2.yml").read_text(encoding="utf-8")
        install = "python3 -m pip install --disable-pip-version-check -r requirements-trace.txt"
        self.assertIn(install, workflow)
        self.assertIn("pyarrow==26.0.1", (ROOT / "requirements-trace.txt").read_text(encoding="utf-8"))
        self.assertLess(workflow.index(install), workflow.index("bash tools/ci_check.sh full"))

    def test_tier2_linker_explicitly_retains_renode_boot_counter(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci-tier2.yml").read_text(encoding="utf-8")
        self.assertIn("cargo rustc --manifest-path firmware/Cargo.toml", workflow)
        self.assertIn("--bin helmet-firmware", workflow)
        self.assertIn("--features renode-sensor-test", workflow)
        self.assertIn("-C link-arg=--undefined=HELMET_BOOT_TICKS", workflow)
        self.assertIn("-C link-arg=--undefined=HELMET_RENODE_STATUS", workflow)

    def test_embassy_msrv_dependency_pins_match_the_committed_lockfile(self) -> None:
        manifest = (ROOT / "firmware" / "Cargo.toml").read_text(encoding="utf-8")
        lockfile = (ROOT / "firmware" / "Cargo.lock").read_text(encoding="utf-8")
        for package, version in (
            ("embassy-time", "0.5.0"),
            ("embassy-time-driver", "0.2.3"),
            ("embassy-time-queue-utils", "0.3.2"),
        ):
            self.assertIn(f'{package} = {{ version = "={version}"', manifest)
            lock_lines = lockfile.splitlines()
            index = lock_lines.index(f'name = "{package}"')
            self.assertEqual(lock_lines[index + 1], f'version = "{version}"')
        self.assertIn('embassy-usb-driver = { version = "=0.3.0"', manifest)
        self.assertIn('name = "embassy-usb-driver"\\nversion = "0.3.0"', lockfile)
        self.assertIn('"embassy-usb-driver 0.2.2"', lockfile)

    def test_renode_startup_uses_bounded_initialization_and_observation_windows(self) -> None:
        template = (ROOT / "firmware" / "renode" / "nrf52840dk.resc.in").read_text(encoding="utf-8")
        commands = [line.strip() for line in template.splitlines() if line.strip()]
        required_order = [
            "machine LoadPlatformDescription @platforms/boards/nrf52840dk_nrf52840.repl",
            'machine LoadPlatformDescriptionFromString "imu: Mocks.DummyI2CSlave @ twi0 0x68"',
            "include @/workspace/firmware/renode/icm42686.py",
            "python \"mc_setup_icm42686('sysbus.twi0.imu', '/tmp/helmet-scenario.json')\"",
            "sysbus LoadELF @/workspace/firmware/target/thumbv7em-none-eabihf/release/helmet-firmware",
            "sysbus.cpu VectorTableOffset __VECTOR_TABLE_ADDRESS__",
            'echo "VECTOR_TABLE_SP_BEGIN"',
            "machine Reset",
            'emulation RunFor "0.001"',
            'echo "BOOT_COUNTER_AFTER_START_BEGIN"',
            'emulation RunFor "0.25"',
            "python \"mc_icm42686_set_fault('none')\"",
            'emulation RunFor "0.25"',
            "python \"mc_icm42686_set_fault('drop')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('none')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('invalid')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('none')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('duplicate')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('none')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('reorder')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('none')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('stale')\"",
            'emulation RunFor "0.1"',
            "python \"mc_icm42686_set_fault('none')\"",
            'emulation RunFor "0.25"',
            "python \"mc_icm42686_set_fault('disconnect')\"",
            'emulation RunFor "0.1"',
            'echo "IMU_LINK_DURING_DISCONNECT_BEGIN"',
            'echo "LOCAL_ALERT_DURING_DISCONNECT_BEGIN"',
            "python \"mc_icm42686_set_fault('none')\"",
            'emulation RunFor "0.1"',
            'echo "IMU_SAMPLES_BEGIN"',
            'echo "IMU_MISSED_BEGIN"',
            'echo "IMU_LINK_BEGIN"',
            'echo "LOCAL_ALERT_BEGIN"',
            'echo "RENODE_BOOT_OK"',
            "quit",
        ]
        # Repeated commands must match successive occurrences, not the first occurrence each time.
        cursor = 0
        for expected in required_order:
            cursor = commands.index(expected, cursor) + 1
        load = "sysbus LoadELF @/workspace/firmware/target/thumbv7em-none-eabihf/release/helmet-firmware"
        vector = "sysbus.cpu VectorTableOffset __VECTOR_TABLE_ADDRESS__"
        self.assertIn(load, commands)
        self.assertLess(commands.index(load), commands.index(vector))
        self.assertLess(commands.index(vector), commands.index(required_order[6]))
        self.assertIn("python \"mc_icm42686_set_fault('stale')\"", commands)
        self.assertIn("python \"mc_icm42686_set_fault('disconnect')\"", commands)
        self.assertFalse(any("`" in command or command.startswith("echo `") for command in commands))

    def test_renode_script_emits_monitor_values_for_every_assertion(self) -> None:
        template = (ROOT / "firmware" / "renode" / "nrf52840dk.resc.in").read_text(encoding="utf-8")
        commands = [line.strip() for line in template.splitlines() if line.strip()]
        values = [
            "sysbus ReadDoubleWord __VECTOR_TABLE_ADDRESS__",
            "sysbus ReadDoubleWord __VECTOR_TABLE_RESET_ADDRESS__",
            'sysbus.cpu GetRegister "SP"',
            'sysbus.cpu GetRegister "PC"',
            "sysbus ReadDoubleWord __BOOT_COUNTER_ADDRESS__",
            "sysbus ReadDoubleWord __STATUS_SAMPLES_ADDRESS__",
            "sysbus ReadDoubleWord __STATUS_MISSED_ADDRESS__",
            "sysbus ReadDoubleWord __STATUS_LINK_ADDRESS__",
            "sysbus ReadDoubleWord __STATUS_ALERT_ADDRESS__",
        ]
        for command in values:
            self.assertIn(command, commands)
            self.assertFalse(any(line.startswith("echo ") and command in line for line in commands))
        self.assertIn('python "print(mc_icm42686_status())"', commands)
        self.assertTrue(
            all(command.startswith('python "') for command in commands if command.startswith("python ")),
            "every Renode Python monitor command must use a quoted expression",
        )
        self.assertIn('echo "RENODE_BOOT_OK"', commands)
        self.assertNotIn("echo RENODE_BOOT_OK", commands)

    def test_renode_boot_counter_regression_remains_intact(self):
        runner = (ROOT / "firmware" / "renode" / "run.sh").read_text(encoding="utf-8")
        resc = (ROOT / "firmware" / "renode" / "nrf52840dk.resc.in").read_text(encoding="utf-8")
        self.assertIn("HELMET_BOOT_TICKS", runner)
        self.assertIn("BOOT_COUNTER_AFTER_START_BEGIN", resc)
        self.assertIn("BOOT_COUNTER_BEGIN", resc)

    def test_renode_system_run_records_exact_provenance(self):
        runner = (ROOT / "firmware" / "renode" / "run.sh").read_text(encoding="utf-8")
        test_source = Path(__file__).read_text(encoding="utf-8")
        for field in ("FIRMWARE_GIT_SHA", "FIRMWARE_ELF_SHA256", "MODEL_SHA256", "SCENARIO_SHA256", "SCENARIO_ID", "SCENARIO_SEED", "SCENARIO_TIMESTAMP_STEP_US"):
            self.assertIn(field, runner)
        self.assertIn("model_revision=icm42686-ds000348-r1.4-v1", runner)
        self.assertIn("model_datasheet_revision=DS-000348-Rev-1.4-2024-11-19", runner)
        self.assertIn("RENODE_VERSION_OUTPUT", runner)

    def test_firmware_boots_in_renode(self) -> None:
        if os.environ.get("HELMET_RENODE_TEST") != "1":
            self.skipTest("Renode boot is an explicit Tier 2 test")
        with tempfile.TemporaryDirectory(prefix="helmet-renode-scenario-") as directory:
            scenario_path = Path(directory) / "scenario.json"
            scenario_path.write_text(
                json.dumps(build_signal_scenario()), encoding="utf-8"
            )
            env = os.environ.copy()
            env["RENODE_SCENARIO_JSON"] = str(scenario_path)
            result = subprocess.run(
                ["bash", "firmware/renode/run.sh"],
                cwd=ROOT, env=env, text=True, capture_output=True, timeout=600, check=False,
            )
        output = result.stdout + "\n" + result.stderr
        diagnostics = [
            line for line in output.splitlines()
            if any(token in line for token in (
                "[renode]", "CPU_SP_AFTER_START", "CPU_PC_AFTER_START",
                "CPU_SP_AFTER_RUN", "CPU_PC_AFTER_RUN", "VECTOR_TABLE_SP_BEGIN", "VECTOR_TABLE_SP_END",
                "VECTOR_TABLE_RESET_BEGIN", "VECTOR_TABLE_RESET_END",
                "BOOT_COUNTER_AFTER_START_BEGIN", "BOOT_COUNTER_AFTER_START_END",
                "BOOT_COUNTER_BEGIN", "BOOT_COUNTER_END", "IMU_SAMPLES_BEGIN", "IMU_SAMPLES_END",
                "IMU_MISSED_BEGIN", "IMU_MISSED_END", "IMU_LINK_BEGIN", "IMU_LINK_END",
                "IMU_LINK_DURING_DISCONNECT_BEGIN", "IMU_LINK_DURING_DISCONNECT_END",
                "LOCAL_ALERT_DURING_DISCONNECT_BEGIN", "LOCAL_ALERT_DURING_DISCONNECT_END",
                "LOCAL_ALERT_BEGIN", "LOCAL_ALERT_END", "ICM42686_MODEL_STATUS",
                "fifo_packets", "read_packets", "write_transactions", "who_am_i",
                "RENODE_BOOT_OK",
            ))
        ]
        print("\n".join(diagnostics))
        self.assertEqual(result.returncode, 0, output[-6000:])
        self.assertIn("RENODE_BOOT_OK", output)
        self.assertRegex(output, r"firmware_git_sha=[0-9a-f]{40}")
        self.assertRegex(output, r"firmware_elf_sha256=[0-9a-f]{64}")
        self.assertIn("model_revision=icm42686-ds000348-r1.4-v1", output)
        self.assertIn("model_datasheet_revision=DS-000348-Rev-1.4-2024-11-19", output)
        self.assertRegex(output, r"model_sha256=[0-9a-f]{64}")
        self.assertIn("scenario_id=M4-SIM-SIGNAL-MODELS", output)
        self.assertRegex(output, r"scenario_seed=[0-9]+")
        self.assertRegex(output, r"scenario_timestamp_step_us=[0-9]+")
        self.assertRegex(output, r"scenario_sha256=[0-9a-f]{64}")
        self.assertIn("1.17.1", output)

        def read_marked_word(begin: str, end: str) -> int:
            match = re.search(
                rf"{begin}\s*(0x[0-9a-fA-F]+|[0-9]+)\s*{end}", output, re.S
            )
            self.assertIsNotNone(match, f"{begin}/{end} vector-table diagnostic missing: {output[-6000:]}")
            value = match.group(1)
            return int(value, 16 if value.lower().startswith("0x") else 10)

        vector_table_sp = read_marked_word("VECTOR_TABLE_SP_BEGIN", "VECTOR_TABLE_SP_END")
        vector_table_reset = read_marked_word("VECTOR_TABLE_RESET_BEGIN", "VECTOR_TABLE_RESET_END")
        print(f"[renode] vector-table initial SP: 0x{vector_table_sp:08x}")
        print(f"[renode] vector-table reset vector: 0x{vector_table_reset:08x}")
        sp = re.search(r"CPU_SP_AFTER_START\s*(0x[0-9a-fA-F]+)", output)
        pc_start = re.search(r"CPU_PC_AFTER_START\s*(0x[0-9a-fA-F]+)", output)
        sp_after = re.search(r"CPU_SP_AFTER_RUN\s*(0x[0-9a-fA-F]+)", output)
        pc_after = re.search(r"CPU_PC_AFTER_RUN\s*(0x[0-9a-fA-F]+)", output)
        self.assertIsNotNone(sp, "Renode post-start stack-pointer diagnostic was missing")
        self.assertIsNotNone(pc_start, "Renode post-start CPU program-counter diagnostic was missing")
        self.assertIsNotNone(sp_after, "Renode post-run stack-pointer diagnostic was missing")
        self.assertIsNotNone(pc_after, "Renode post-run CPU program-counter diagnostic was missing")
        print(f"[renode] SP after start: {sp.group(1)}")
        print(f"[renode] PC after start: {pc_start.group(1)}")
        print(f"[renode] SP after run: {sp_after.group(1)}")
        print(f"[renode] PC after run: {pc_after.group(1)}")
        sp_value = int(sp.group(1), 16)
        sp_after_value = int(sp_after.group(1), 16)
        self.assertGreaterEqual(vector_table_sp, 0x20000000, "ELF vector-table SP is below nRF52840 RAM")
        self.assertLessEqual(vector_table_sp, 0x20040000, "ELF vector-table SP is above nRF52840 RAM")
        self.assertEqual(vector_table_sp % 8, 0, "ELF vector-table SP is not 8-byte aligned")
        self.assertLessEqual(sp_value, vector_table_sp, "Renode SP after start is above the ELF vector-table initial SP")
        self.assertGreaterEqual(sp_value, 0x20000000, "Renode SP after start is below nRF52840 RAM")
        self.assertLessEqual(sp_value, 0x20040000, "Renode SP after start is above nRF52840 RAM")
        self.assertEqual(sp_value % 8, 0, "Renode SP after start is not 8-byte aligned")
        self.assertGreaterEqual(sp_after_value, 0x20000000, "Renode SP after run is below nRF52840 RAM")
        self.assertLessEqual(sp_after_value, 0x20040000, "Renode SP after run is above nRF52840 RAM")
        self.assertEqual(sp_after_value % 8, 0, "Renode SP after run is not 8-byte aligned")
        self.assertEqual(vector_table_reset & 1, 1, "ELF reset vector does not select Thumb state")
        self.assertLess(vector_table_reset & ~1, 0x00100000, "ELF reset vector is outside nRF52840 flash")
        pc_start_value = int(pc_start.group(1), 16)
        pc_after_value = int(pc_after.group(1), 16)
        self.assertGreater(pc_start_value & ~1, vector_table_reset & ~1,
                           "Renode PC did not advance beyond the ELF reset vector during the initialization window")
        self.assertGreater(pc_start_value, 0, "Renode PC after start is null")
        self.assertLess(pc_start_value, 0x00100000, "Renode PC after start is outside nRF52840 flash")
        self.assertLess(pc_after_value, 0x00100000, "Observed PC is outside nRF52840 flash")
        self.assertGreater(pc_after_value, 0, "Renode PC after run is null")
        counter_after_start = read_marked_word("BOOT_COUNTER_AFTER_START_BEGIN", "BOOT_COUNTER_AFTER_START_END")
        counter_after_run = read_marked_word("BOOT_COUNTER_BEGIN", "BOOT_COUNTER_END")
        print(f"[renode] boot counter after initialization: {counter_after_start}")
        print(f"[renode] boot counter after bounded run: {counter_after_run}")
        self.assertGreater(counter_after_run, counter_after_start,
                           "Firmware boot counter did not advance during the bounded observation window")
        self.assertGreater(counter_after_run, 2,
                           "Firmware boot counter did not exceed the M2 acceptance threshold")
        imu_samples = read_marked_word("IMU_SAMPLES_BEGIN", "IMU_SAMPLES_END")
        imu_missed = read_marked_word("IMU_MISSED_BEGIN", "IMU_MISSED_END")
        link_during_disconnect = read_marked_word(
            "IMU_LINK_DURING_DISCONNECT_BEGIN", "IMU_LINK_DURING_DISCONNECT_END"
        )
        alert_during_disconnect = read_marked_word(
            "LOCAL_ALERT_DURING_DISCONNECT_BEGIN", "LOCAL_ALERT_DURING_DISCONNECT_END"
        )
        link_after_reconnect = read_marked_word("IMU_LINK_BEGIN", "IMU_LINK_END")
        self.assertGreater(imu_samples, 0, "Renode firmware did not acquire ICM-42686 samples")
        self.assertGreater(imu_missed, 0, "Renode stale-input phase did not reach the acquisition scheduler")
        self.assertEqual(link_during_disconnect, 0, "sensor link remained connected during modeled disconnect")
        self.assertEqual(alert_during_disconnect, 1, "local alert intent was not retained during sensor-channel loss")
        self.assertEqual(link_after_reconnect, 1, "sensor link did not recover after the modeled reconnect")
if __name__ == "__main__":
    unittest.main()
