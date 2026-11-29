# Progress

- M1 done: shop, seeded traffic, telemetry plumbing, judge, CI file.
- M2 gate passed on 2026-11-29: `results/m2_gate.jsonl` (3 of 3 PROVEN, 60 of 60 runs as required).
  The first attempt labelled inc-d4a1 UNKNOWN because other work loaded the laptop
  (`results/m2_gate_first_attempt_noisy_host.jsonl`). Lab fix: one sandbox at a time, plus a host-noise
  check that looks only at the probe process and marks such runs invalid.
