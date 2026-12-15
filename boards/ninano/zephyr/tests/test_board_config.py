#!/usr/bin/env python3
"""Static migration checks, NOT electrical/flight qualification.

python3 boards/ninano/zephyr/tests/test_board_config.py
"""
from pathlib import Path
import json
import shlex
import subprocess
import unittest

BOARD = Path(__file__).resolve().parents[1]
ROOT = BOARD.parents[2]


class ZephyrConfigTest(unittest.TestCase):
    def test_standard_nora_unchanged(self):
        subprocess.run(
            ["git", "diff", "--exit-code", "v1.18.0", "--", "boards/cuav/nora"],
            cwd=ROOT, check=True, capture_output=True,
        )

    def test_upstream_control_and_reset_code_retained(self):
        for path in (
            "src/modules/fw_att_control/FixedwingAttitudeControl.cpp",
            "src/modules/fw_rate_control/FixedwingRateControl.cpp",
            "src/modules/fw_lateral_longitudinal_control/FwLateralLongitudinalControl.cpp",
            "src/modules/vtol_att_control/tailsitter.cpp",
            "src/lib/timesync/Timesync.cpp",
        ):
            upstream = subprocess.check_output(["git", "show", "v1.18.0:" + path], cwd=ROOT)
            self.assertEqual((ROOT / path).read_bytes(), upstream, path)
        upstream = subprocess.check_output(
            ["git", "show", "v1.18.0:boards/cuav/nora/src/init.c"], cwd=ROOT,
        )
        self.assertEqual((BOARD / "src/init.c").read_bytes(), upstream)
        self.assertIn(b"px4_arch_configgpio(io_timer_channel_get_gpio_output(i));", upstream)
        hal = (ROOT / "platforms/nuttx/src/px4/stm/stm32_common/io_pins/io_timer.c").read_text()
        function = hal.split("uint32_t io_timer_channel_get_gpio_output(", 1)[1].split("\n}", 1)[0]
        self.assertIn("GPIO_OUTPUT_CLEAR", function)
        self.assertIn("GPIO_PUSHPULL", function)

    def test_board_identity_and_bootloader_compatibility(self):
        prototype = json.loads((BOARD / "firmware.prototype").read_text())
        self.assertEqual(prototype["board_id"], 1009)  # Existing bootloader identity, NOT a new allocation.
        self.assertEqual(prototype["summary"], "NINANO-ZEPHYR")
        hw = (BOARD / "src/hw_config.h").read_text()
        self.assertRegex(hw, r"#define BOARD_TYPE\s+1009\b")
        self.assertRegex(hw, r"#define APP_LOAD_ADDRESS\s+0x08020000\b")
        self.assertIn("CONFIG_SYSTEMCMDS_BL_UPDATE=n", (BOARD / "default.px4board").read_text())
        for name in ("nsh", "bootloader"):
            config = (BOARD / "nuttx-config" / name / "defconfig").read_text()
            self.assertIn('CONFIG_ARCH_BOARD_CUSTOM_DIR="../../../../boards/ninano/zephyr/nuttx-config"', config)
            self.assertNotIn("boards/cuav/nora", config)
        self.assertFalse((BOARD / "extras/cuav_nora_bootloader.bin").exists())
        self.assertFalse((BOARD / "extras/ninano_zephyr_bootloader.bin").exists())

    def test_separate_rc_hrt_can_and_pwm_timers(self):
        config = (BOARD / "default.px4board").read_text()
        header = (BOARD / "src/board_config.h").read_text()
        timers = (BOARD / "src/timer_config.cpp").read_text()
        self.assertIn("CONFIG_RC_INPUT_SBUS_CAPTURE=y", config)
        self.assertIn("CONFIG_BOARD_UAVCAN_TIMER_OVERRIDE=6", config)
        self.assertRegex(header, r"#define HRT_TIMER\s+2\b")
        self.assertRegex(header, r"#define BOARD_SBUS_TIM3_GPIO\s+.*GPIO_TIM3_CH1IN_2")
        self.assertNotIn("Timer::Timer3,", timers)
        self.assertNotIn("Timer::Timer2,", timers)
        self.assertNotIn("Timer::Timer6,", timers)

    def test_can_attitude_contract(self):
        config = (BOARD / "default.px4board").read_text()
        self.assertIn("CONFIG_EXAMPLES_CAN_ATTITUDE=n", config)
        self.assertIn("CONFIG_DRIVERS_UAVCAN=y", config)  # Disable only the custom app, not DroneCAN.
        dsdl = ROOT / "src/drivers/uavcan/libdronecan/dsdl/uavcan/equipment/ahrs/1005.CustomAttitude.uavcan"
        fields = [line.strip() for line in dsdl.read_text().splitlines() if line.strip() and not line.startswith("#")]
        self.assertEqual(fields, ["float16[3] roll_pitch_yaw"])
        for startup in (BOARD / "init").iterdir():
            self.assertNotIn("can_attitude start", startup.read_text())

    def test_compiled_rc_and_can_configuration(self):
        path = ROOT / "build/ninano_zephyr_default/compile_commands.json"
        if not path.exists():
            self.skipTest("Build ninano_zephyr_default to verify compiled configuration")
        entries = json.loads(path.read_text())
        commands = {Path(row["file"]).name: shlex.split(row["command"]) for row in entries}
        self.assertIn("TimerRCInput.cpp", commands)
        self.assertNotIn("RCInput.cpp", commands)
        self.assertNotIn("bl_update.c", commands)
        for source in ("can_attitude_example.cpp", "can_attitude_main.cpp", "can_attitude_start.cpp"):
            self.assertNotIn(source, commands)
        for flag in ("-DCONFIG_ARCH_BOARD_NINANO_ZEPHYR", "-DUAVCAN_NUM_IFACES=2",
                     "-DUAVCAN_STM32H7_NUM_IFACES=2", "-DUAVCAN_DRIVER=uavcan_stm32h7",
                     "-DUAVCAN_STM32H7_TIMER_NUMBER=6"):
            self.assertIn(flag, commands["uavcan_main.cpp"])


if __name__ == "__main__":
    unittest.main()
