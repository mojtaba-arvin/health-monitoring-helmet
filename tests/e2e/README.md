# M3 end-to-end software verification

The M3 integration test consumes the accepted M2 Renode implementation-verification report as a pinned source fixture, validates its boot/vector/PC/counter assertions, then sends only bounded synthetic operational-state events through the gateway HTTP API and reads them through the dashboard's same-origin WSGI application.

The test covers current, stale, fault, replayed, unavailable-on-failure UI semantics, and rejection of raw physiological payload fields. It does not launch a new Renode instance, use physical hardware, process human data, or establish physiological, clinical, safety, or production performance.
