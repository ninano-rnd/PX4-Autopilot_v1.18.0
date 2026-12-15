# NINANO-ZEPHYR (Yellow hardware), PX4 v1.18.0

Dedicated board port derived from CUAV Nora. `boards/cuav/nora/` remains exactly
as shipped in `v1.18.0`. This configuration is **not** for a standard CUAV Nora.
It carries the existing Zephyr hardware wiring, not a newly verified pinout.

## Build and identity

```sh
make ninano_zephyr_default -j6
```

Application candidate:
`build/ninano_zephyr_default/ninano_zephyr_default.px4`

Build one target at a time: NuttX targets share generated submodule state. If
switching between bootloader/application configurations leaves a stale cache,
reconfigure the application with `cmake --fresh -S . -B build/ninano_zephyr_default
-G Ninja -DCONFIG=ninano_zephyr_default` before building again.

- PX4 hardware name: `NINANO_ZEPHYR`.
- Application USB product: `PX4 NINANO ZEPHYR`.
- Firmware board ID remains **1009** to match the existing Nora-compatible
  bootloader. It is not a newly allocated Zephyr board ID. QGC/USB identity alone
  must not be used to choose a firmware image: a stock Nora image is not this port.
- USB VID/PID and flash layout are retained for compatibility, not newly assigned.
- No replacement bootloader binary is bundled with the Zephyr application;
  `CONFIG_SYSTEMCMDS_BL_UPDATE=n` explicitly disables application-side updating.
- The separate `ninano_zephyr_bootloader` target is for build/inspection only.
  It automatically exports a binary to `boards/ninano/zephyr/extras/`; remove this
  generated export before returning to the application build. Do not check it in.
  **Do not upload it or enable `bl_update` as part of this migration.** The
  historical hardware setup retained an ArduPilot bootloader. Bootloader USB
  detection and reset-time electrical behavior require their own review.

## Upstream control and reset behavior

Use v1.18.0 FW attitude/rate/longitudinal controllers and tailsitter transition/
Quad-chute logic unchanged. Do not reapply the old `q_current(_R)` workaround,
heading workaround, airspeedless-transition override, or timesync workaround.
The v1.18.0 implementations are the comparison baseline. The operator explicitly
chose not to port the extra airspeedless-transition time condition; FW frame and
heading integration will be checked with px4_pilot. The old timesync reset/reseed
patch also remains excluded pending a separate decision; it is not equivalent to
upstream's reset-only behavior.

`src/init.c` is the unmodified v1.18.0 Nora implementation, including:

```c
px4_arch_configgpio(io_timer_channel_get_gpio_output(i));
```

This drives configured PWM pins push-pull LOW on the application reset path and
at early application startup, retaining the upstream 100 ms pre-reset delay.
Upstream fix: `54f886288ba847660c1c65fd19118e92b68b57b3`.
This does **not** prove a safe level during MCU reset or the installed bootloader,
nor that the reported intermittent motor spin has been eliminated.

## Retained hardware support

- SPI1 BMI088, SPI4 ICM42688P/MS5611, SPI6 ICM45686/MS5611.
- RM3100 on SPI2 with opt-in raw Y-axis reversal (`-M 2`).
- Application USB VBUS detection uses PG0 active-low; PA9/PH15 are NC according
  to the earlier board investigation. The bootloader path has not been redesigned.
- Use `init/rc.board_sensors` for the actual rotations and fallback drivers.
  The old porting-history document contains earlier, superseded rotations.
- UART7 console configuration is preserved; PB4 is dedicated to SBUS capture.

| Function | Timer |
|---|---|
| High resolution clock | TIM2 CH3 |
| SBUS input, PB4 AF2 | TIM3 CH1/CH2 |
| DroneCAN clock | TIM6 |
| PWM outputs | TIM5, TIM4, TIM1, TIM12 |
| RGB LED / buzzer | TIM8 / TIM15 |

## RC_IN compatibility

`CONFIG_RC_INPUT_SBUS_CAPTURE=y` selects the existing dedicated
`TimerRCInput.cpp` in place of the upstream UART `RCInput.cpp`. Standard Nora and
other boards leave this option disabled. It uses v1.18.0 `ModuleBase`, NuttX IRQ,
ScheduledWorkItem, `sbus_parse()` and `input_rc` APIs.

- Standard inverted 100 kbaud SBUS, 8E2, only; not CRSF/GHST/DSM/PPM.
- Hardware-captured edges, bounded queue, parity/framing checks; no GPIO polling.
- Stale frames (>50 ms) rejected; established reception lost for >100 ms publishes
  `rc_lost=true`, `rc_failsafe=true`, and zero channels.
- Host tests exercise the decoder and capture-width arithmetic, not interrupt
  latency, physical input voltage, queue stress, or the actual failsafe latency.

Configuration on a secured, propeller-free bench (not automatically changed):

```sh
param set RC_PORT_CONFIG 0
param set RC_INPUT_PROTO 2
```

`-1` is also accepted but still means fixed SBUS, not protocol scanning. UART
arguments are rejected. Observe with `rc_input status` and `listener input_rc`.
Verify all channels/switches, receiver failsafe, signal unplug/reconnect, startup
order, repeated driver start/stop, HRT continuity and CAN traffic under CPU load.
See [TIM3_SBUS.md](TIM3_SBUS.md) for the detailed transport test procedure.

## can_attitude

**Disabled in the default firmware:** `CONFIG_EXAMPLES_CAN_ATTITUDE=n` excludes
the application from compilation/linking. This does not disable the DroneCAN
`uavcan` driver or remove the custom DSDL/source. Only an explicitly reviewed
opt-in build with `CONFIG_EXAMPLES_CAN_ATTITUDE=y` provides the commands below;
even that build does not start the app from board startup scripts.

- Requires an already running DroneCAN `uavcan` node.
- Uses custom DSDL `uavcan.equipment.ahrs.CustomAttitude`, type ID **1005**,
  `float16[3] roll_pitch_yaw` (radians).
- Transmits new `vehicle_attitude` samples from a loop limited to approximately
  200 Hz. This is the raw hover/BODY-frame Euler attitude, **not** the FW-adapted
  attitude used inside the tailsitter controller. Existing wire behavior is kept.
- Uses the existing node mutex for publisher creation and broadcast.
- AppState accesses are adapted to v1.18.0 atomic `store()` APIs.
- The earlier opt-in application build was checked against the driver's STM32H7
  backend and two CAN interfaces; the DroneCAN clock driver continues to use TIM6.

Bench-only commands after isolating receiving actuators and verifying the CAN
bitrate, node IDs and termination: `can_attitude start`, `can_attitude status`,
`can_attitude stop`. Wait for stopped status before stopping/restarting `uavcan`.
Do not issue concurrent starts or restart the CAN node while this app holds it.
Actual bus transmission, receive-side decoding and bus load are not validated
by a successful firmware build.

## Required reboot-safety gate (all propellers removed)

The reported fault occurred roughly once per 20 QGC reboots after compass
calibration, affecting one or all motors. It remains **unresolved on hardware**
until measured and reproduced under controlled conditions.

1. Save the existing parameters, application image, firmware hash and bootloader
   identity before any upload. Review output assignments, ESC protocol and safety
   settings; do not blindly load SITL parameters or reset calibration data.
2. Disconnect propulsion power where possible and instrument FC output and ESC
   input with an oscilloscope/logic analyzer. Capture the complete reset,
   bootloader and application-startup interval. An ULog alone misses early GPIO.
3. After application-only upload, verify `ver all` reports the intended build and
   `NINANO_ZEPHYR`. Verify sensor instances/orientations, RC, USB and CAN first.
4. With propellers still removed and equipment secured, test QGC reboot after
   calibration, normal software reboot, cold power-on, ESC-powered/FC-reset, and
   USB connected/disconnected cases. Check every motor output, not only motor 1.
5. Record at least 100 QGC reboot captures as an initial regression screen, plus
   the other startup combinations. **Zero failures in 100 trials is not proof of
   safety or flight qualification.** Any unexpected motor command/spin fails the
   gate; inspect the installed bootloader, ESC signal-loss behavior and circuitry.

No hardware upload, reboot, arm command or motor/CAN bench command is performed
by creating or building this port.

## Companion application

The independent `pilot_ws` submodule provides `px4_pilot` on ROS 2 Jazzy, not an
application running on the FC. Select its explicit `px4-v1.18.0-zephyr` profile;
see [the companion integration guide](../../../pilot_ws/docs/PX4_V118_MIGRATION.md)
for the host build, matching event metadata and remaining deployment checks.

## Local checks

```sh
python3 boards/ninano/zephyr/tests/test_board_config.py
cmake -S src/drivers/rc_input/tests -B /tmp/zephyr-sbus-tests -DSBUS_SANITIZERS=ON
cmake --build /tmp/zephyr-sbus-tests
ctest --test-dir /tmp/zephyr-sbus-tests --output-on-failure
```
