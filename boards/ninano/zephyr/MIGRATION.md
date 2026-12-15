# v1.18.0 migration validation snapshot

Local checkout: `/home/sim/dev/PX4-Autopilot_v1.18.0`

Branch: `goshawk/v1.18.0-migration` (uncommitted migration, not pushed)

Base: `v1.18.0`, `935addf1d6bec6e955b155494a52e7eb4b750eb3`.
Source: `/home/sim/dev/PX4-Autopilot`, `d5907318ceba818d4a1681936936fd6d872cafab`
plus the local Goshawk airframe/model changes. Original checkout was not edited
by this migration step. Independent submodule worktrees are used.

## Retained versus upstream

- Dedicated `boards/ninano/zephyr/`; standard `boards/cuav/nora/` has no diff
  against v1.18.0.
- FW attitude/rate/lateral-longitudinal, VTOL/tailsitter and timesync source trees
  remain upstream v1.18.0. Do not double-apply earlier controller/frame fixes.
- Zephyr `src/init.c` is byte-identical to upstream Nora, including the PWM
  push-pull LOW reset fix. Installed bootloader behavior is not established.
- PB4/TIM3 SBUS, Zephyr sensors/USB wiring, RM3100 optional axis reversal and
  `can_attitude` are retained as custom hardware/application changes.
- HRT TIM2, SBUS TIM3 and DroneCAN TIM6 are separate. PWM timer configuration
  uses neither of these timers.
- `can_attitude` source is retained but **disabled in the current default build**
  (`CONFIG_EXAMPLES_CAN_ATTITUDE=n`). DroneCAN itself remains enabled. Its prior
  opt-in build preserved type 1005 / float16[3] radians, BODY-frame convention and
  approximately 200 Hz loop, with the required AppState atomic stores. Driver/app
  backend and two-interface definitions were checked in that earlier build.
- Shared code changes are limited to explicit NuttX board-header dependencies,
  a Zephyr-only bootloader compilation define, opt-in RC transport selection,
  optional RM3100 raw-axis reversal and DroneCAN mutex accessors.
- Application board ID 1009 and flash layout retained. `bl_update` explicitly
  disabled; no replacement bootloader binary in the application ROMFS.

## Subsequent operator decisions and current defaults

- Default Zephyr application rebuilt with `can_attitude` excluded: PASS. The ELF
  has no `can_attitude_main`; `uavcan_main` and TIM6/two-interface support remain.
  Updated board tests: 6/6 PASS. Current image is 1,898,412 / 1,966,080 bytes
  (96.56% flash), approximately 66 KiB remaining.
- Do not port the old airspeedless-transition time guard. FW attitude frame and
  heading implementations remain upstream; the operator will check pilot integration.
- Timesync reset/reseed customization is still excluded, not proven equivalent to
  upstream. No new flight-controller/timesync changes were made for deployment.
- Docker sources/templates are now migrated, without private overrides/tokens/logs.
  Agent source registration is restored at v2.4.3 commit `73622810d984349b80bbac0ef55fc0b694d62222`.
  See [Docker/Agent deployment](../../../Tools/simulation/jsbsim/docker/MIGRATION.md).
- Default-off build log: `/tmp/px4-v1.18.0-zephyr-can-disabled-build.log`.

## Earlier software checks (2026-11-24 UTC, CAN app enabled at that time)

| Check | Result |
|---|---|
| `make ninano_zephyr_default -j6` | PASS |
| ELF symbols: `can_attitude_main`, `TimerRCInput`, reset and VBUS handlers | Present |
| `make px4_sitl_default -j6` | PASS |
| `cmake --build build/px4_sitl_default --target jsbsim_bridge -j4` | PASS; not launched |
| Sanitized standalone SBUS tests (ASan + UBSan) | 1/1 PASS |
| `boards/ninano/zephyr/tests/test_board_config.py` | 6/6 PASS |
| `Tools/simulation/jsbsim/tests/test_goshawk_profile.py` | 6/6 PASS |
| Core controller/timesync/Nora diff against v1.18.0 | Empty |
| Changed project C/C++ | PX4 astyle applied |
| `git diff --check`, staged and unstaged tracked files | PASS |

Application image: `build/ninano_zephyr_default/ninano_zephyr_default.px4`.
That earlier opt-in CAN build used 1,900,896 / 1,966,080 bytes (96.68%). The artifact
has since been replaced by the default-off build described above. Neither figure
establishes runtime stack/work-queue/IRQ headroom.

Bootloader **compile-only** also passed. The generated board `extras/` binary
was removed from the source tree afterward; it is not a deployment candidate.
An initial concurrent application/bootloader rebuild failed because both targets
share NuttX generated state. Sequential builds with a fresh application CMake
cache passed. Do not build different targets concurrently in this checkout.

Logs: `/tmp/px4-v1.18.0-zephyr-final-build.log`,
`/tmp/px4-v1.18.0-sitl-final-build.log`, `/tmp/px4-v1.18.0-jsbsim-build.log`,
`/tmp/px4-v1.18.0-zephyr-bootloader-build.log`.

## Simulation and pilot_ws boundaries

The Goshawk airframe and three locally modified model XMLs match the source
checkout byte-for-byte. Current modeled mass is approximately **4 kg**, not the
older 5 kg snapshot; the regression expectation was corrected without changing
model physics. Some model comments still describe the older 5 kg configuration.
No coefficient, gain or model-reference retuning was done during migration.

Eleven message definitions match the source after removing comments/whitespace:
VehicleAttitude, VehicleGlobalPosition, VehicleLocalPosition, VehicleStatus,
HomePosition, BatteryStatus, VehicleLandDetected, OffboardControlMode,
TrajectorySetpoint, VehicleAttitudeSetpoint and InputRc. This is not a complete
pilot_ws compatibility qualification; live DDS transport still requires validation.
The subsequent pilot migration
added an explicit `px4-v1.18.0-zephyr` profile: its ten pilot message declarations
and versioned DDS routes were verified against this source. Fresh ROS dependencies
and a Zenoh-enabled x86-64 build of `pilot_interfaces`, `px4_msgs` and `pilot` passed;
24 C++ functional tests and 11 new profile tests passed. Installed event metadata
matches this Zephyr build. Existing full-suite model/style failures were reproduced
in an isolated unmodified pilot baseline, not suppressed. See
[the pilot migration guide](../../../pilot_ws/docs/PX4_V118_MIGRATION.md).
No old workspace build/install trees or saved SITL parameters were reused.

No full SILS flight, ARM64 pilot deployment build or live FC–Agent–pilot integration
was performed. v1.18.0 TECS now adds `FW_PSP_OFF` to its pitch output; compare this
before attributing a changed trim attitude to the aerodynamics. Some copied legacy
ArUco helper files retain pre-existing whitespace warnings; they are not part of
the flight-control port.

## Hardware gates remain open

No firmware upload, CAN transmission, motor test or flight was performed.
The RC tests do not validate PB4 electrical levels, interrupt timing, queue
stress, actual failsafe latency or receiver recovery. CAN wire interoperability
and load are unverified. The intermittent reboot motor-spin fault is not proven
resolved. Follow the propeller-free, instrumented acceptance procedure in
[README.md](README.md) before any flight use.
