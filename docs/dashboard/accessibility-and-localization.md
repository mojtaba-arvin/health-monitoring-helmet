# Dashboard accessibility and localization

The local dashboard provides a keyboard-first interface, screen-reader landmarks, visible focus, reduced-motion support, forced-colors compatibility, scalable native controls, and English/Persian locale selection.

## Keyboard and assistive technology

- Every dashboard page exposes a visible-on-focus **Skip to main content** link.
- The main landmark is focusable so skip navigation transfers focus to the page content.
- Navigation landmarks have explicit accessible names; dynamic connection, freshness, replay, and diagnostics updates use status/live regions.
- Inputs remain native controls with associated labels. Focus indicators are not removed.
- Statuses include explicit text tokens; color is supplementary and never the only status signal.
- The reduced-motion preference disables non-essential motion, while forced-colors mode preserves focus and control boundaries.

## Languages and direction

The language selector supports English (en, left-to-right) and Persian (fa, right-to-left). Dictionaries are served as same-origin static JSON from /i18n/; the runtime updates lang, dir, text, accessible names, and placeholders without inserting HTML. The preference is held only in the current page; no cookie, local storage, or session storage is used.

HelmetAccessibility.formatNumber and HelmetAccessibility.formatDateTime use Intl.NumberFormat and Intl.DateTimeFormat with the selected locale. Invalid numeric/date values render as an em dash. Date formatting is UTC unless a caller explicitly supplies a different time zone.

The operational state tokens **UNAVAILABLE**, **STALE**, **INVALID**, **FAULT**, and **DANGER** remain identical across locales. Descriptive copy may be translated, but state classification, security denials, and error semantics must not change with language.

## Security and product boundary

Locale dictionaries and accessibility assets are served from the same-origin allowlist and retain no-store, nosniff, no-referrer, and restrictive Content Security Policy headers. The runtime never persists or copies bearer tokens. Translation uses textContent and attributes only; it does not interpret dictionary values as HTML.

Localization does not alter authorization, device/profile scope, freshness thresholds, replay provenance, or failure behavior. Synthetic/bench traces remain non-clinical. Accessibility tests do not establish physical M4/HIL acceptance or scientific M5 acceptance.
