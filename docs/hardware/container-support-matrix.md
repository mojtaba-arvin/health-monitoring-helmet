# Container and hardware support matrix

This matrix is the operator-facing truth for the pull-and-run software release. Software support, inclusion in an image, host conformance, target build, and physical acceptance are independent states.

| Capability or target | Software implementation | Image inclusion | Host conformance | Target build | Physical acceptance | Product status |
|---|---|---|---|---|---|---|
| Gateway and Dashboard | Implemented | Included in product image | Container smoke required | N/A | N/A | Demo Mode |
| Native Rust profile resolver | Implemented in helmet-py | Included in product image | Resolver contract tests | N/A | Does not establish physical support | Software-supported |
| MAX30102 / MAX86141 PPG | Host-side driver crates exist | Not a production device package | Host tests do not prove physical behavior | No selected target pairing | Not established | Unsupported for plug-and-play |
| BMI270 / LSM6DSOX / ICM-42686 IMU | Host-side driver crates exist | Not a production device package | Host tests do not prove physical behavior | No selected target pairing | Not established | Unsupported for plug-and-play |
| Renode nRF52840 simulator | Simulator BSP/profile | Firmware CI artifact, not a sensor product image | Simulator checks only | Simulator target | Not applicable | Simulator only |
| Physical helmet assembly | No complete production assembly profile | None | Not established | Not established | Not established | Unsupported |

## Operator behavior

- The local product and synthetic Demo Mode are available without hardware.
- The current built-in Driver Catalog is empty by design. The UI must report that fact as **UNSUPPORTED — no packaged production driver/profile**, not suggest manual driver IDs or ask the operator to install or write code.
- A future device may be labelled software-supported only when its exact profile, driver implementation, compatibility metadata, required runtime artifacts, and conformance tests ship together in the image.
- A software-supported device remains **PHYSICAL ACCEPTANCE NOT ESTABLISHED** until the exact board/assembly, power, calibration, and HIL evidence is recorded.
- No physical, physiological, clinical, safety, regulatory, or scientific claim follows from image inclusion or host tests.

This matrix does not select a bill of materials or silently promote a candidate sensor to a supported device.

The container image release is not complete until the exact published digest passes the offline clean-host smoke test. The initial workflow targets linux/amd64 only; arm64 remains unsupported by the image until its own build and acceptance run are published.
