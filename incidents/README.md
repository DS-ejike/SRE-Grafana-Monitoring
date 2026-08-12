# Incident Evidence

Run `make incident` after starting the stack. The drill writes two files into `incidents/generated/`:

- `INC-<timestamp>.json`: machine-readable timestamps and calculated reliability measurements.
- `INC-<timestamp>.md`: completed post-incident report.

Generated evidence is intentionally ignored by Git except for `.gitkeep`, because every run should capture fresh local measurements rather than committed sample numbers.
