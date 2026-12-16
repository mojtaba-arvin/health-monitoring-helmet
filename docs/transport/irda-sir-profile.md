# Profile-declared IrDA SIR transport

This adapter connects the existing bounded pulse engine in `firmware/irda_sir` to a profile-selected timer/controller route. It does not introduce a second codec or select an optical transceiver.

## Required profile declaration

The selected hardware profile must expose all of:

- `IrdaSir`
- `TimerCapture`
- `TimerOutput` (the HAL output-compare capability)
- `GpioOutput`

It must contain the exact device instance configured with role `irda-link`. That device's `required_capabilities` must include the same set. The runtime route must identify one shared timer, a capture channel, a compare channel, RX/TX pins, pulse polarity, and the timer frequency.

The configured timer frequency must match both the controller counter and the selected `TimingProfile`. The current `SIR_115200_16MHZ` profile is pinned to 16 MHz; an 8 MHz or otherwise mismatched timer is rejected rather than silently changing the baud rate.

## Hardware-controller contract

A BSP implements `IrdaSirController` using the selected timer capture/compare resources and hardware event routing such as GPIOTE/PPI or an equivalent controller. In particular:

- `schedule_tx_frame` receives the complete bounded pulse schedule and must arm it atomically in hardware.
- Timing-critical edges must not be generated in a software loop or a per-edge interrupt.
- The controller returns TX to its inactive level at the declared frame-end counter value.
- The adapter exposes a saturating `error_count()` for fail-closed malformed captures, controller faults, and receive-engine failures; caller misuse and an ordinary busy-line response are not counted.
- RX capture reports timer-counter edge timestamps from the same counter used by TX scheduling. The BSP copies capture-register values into a bounded ISR/ring buffer before a later edge can overwrite them; `capture_rx_edge` drains one edge, returns empty only when the bounded poll expires, and reports overflow as an explicit controller error that aborts the partial frame.
- `line_idle`, `abort`, and the completion flag are part of the controller's fail-closed contract.

No UARTE-based IrDA approximation is permitted by this adapter. A board-specific controller implementation remains a separate BSP responsibility.

## Engine integration and lifecycle

The firmware pulse engine implements the transport crate's `SirPulseEngine` contract. The adapter delegates byte encoding, pulse validation, receive-window checks, frame decoding, and partial-frame reset to that engine.

The adapter enforces:

- bounded transmit pulse capacity and ordered, non-overlapping pulse intervals;
- one half-duplex direction at a time;
- line-idle checks before TX and RX;
- timer-frequency and profile-instance matching;
- pulse-edge pairing and counter monotonicity on RX;
- complete-frame-only delivery;
- explicit fault, abort, suspend, resume, and recovery transitions.

A malformed capture latches a recoverable fault and cancels pending hardware work. Suspend discards all partial TX/RX state; resume starts a fresh idle session.

## Evidence boundary

The adapter reports only `ProfileDeclaredSoftwareOnly`. A profile declaration, Renode/simulator run, successful compile, or software test does not prove a physical optical link. No physical transceiver, board pin route, optical range, power budget, EMC behavior, mechanical fit, safety, or production readiness is claimed here.

The ADR-0029 controller choice and pin/timer route remain authoritative. The TFBS4711 remains a candidate only unless a separate source review and physical evidence explicitly select it.
