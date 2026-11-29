# Decisions

1. **One sandbox at a time.** The first M2 gate attempt ran two in parallel while other work loaded the laptop, and
   two REVERT runs looked slow. The Judge answered UNKNOWN, which was right. Instead of loosening the rule, the lab
   now runs one sandbox at a time and refuses to count runs on a busy host. The noise check reads only the probe's
   own scheduling delay, so it cannot favour a condition.
2. **Thresholds were set from healthy runs before the gate**, with room on both sides (checkout p95 about 0.5 s
   healthy, limit 1.5 s, broken about 3.2 s).
3. **Two race faults were made wider** because they did not reproduce every time. Two held-out faults (missing cart
   index, duplicate order race) were changed for this reason, before any model had seen any case.
4. **Trees instead of images.** Building 20 images per suspect is slow on 8 GB. A git tree in a volume is exact,
   cacheable and read-only.
5. **Lexical retrieval.** pgvector holds hashed word vectors fused with Postgres full-text rank. It needs no model
   and no quota. A neural embedding is the first upgrade.
6. **Per-incident database users instead of SQL filtering.** Checking SQL text is easy to get wrong.
7. **Plain REST for the model.** Model turns are stored and echoed unchanged so provider thought signatures survive.
8. **The alert is part of the scenario.** It is fixed before any experiment. The system does not choose which
   symptom it will be judged on.
9. **Screens cannot prove.** Two runs per condition can at most give SUPPORTED.
10. **Gemini free tier.** The owner's choice. Daily quota pauses an investigation and it resumes later.
11. **Schema fixes.** Sandboxes build a fresh database, so reverting a migration file works there. Production would
    need a new forward migration; the Fixer is told to prefer one, but the lab does not enforce it.
