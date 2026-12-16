# Reliability coverage checklist

Use when a feature calls another service, queue, third party or shared resource,
or runs under load. Surface as a batched opt-in/out during discover-acs Step 3
(cross-cutting pass). Terms: `${DAE_CORE}/references/vocabulary.md`.

- [ ] **SLO**: the user-visible measure, its target and window, and where it is observed.
- [ ] **Dependency down**: for each dependency, what the user sees (graceful degradation) and what is logged.
- [ ] **Blast radius**: who is affected by a failure here, and the cap.
- [ ] **Timeouts and retries**: each hop's timeout fits its caller's; retries use backoff, jitter and a cap.
- [ ] **Backpressure**: queue or buffer bound, and the full behavior (block, drop or reject).
- [ ] **Load shedding**: what is refused first under overload, and what the caller sees.
- [ ] **Idempotent writes**: the key, where it is stored, for how long.
- [ ] **Rollback**: replacing working behavior ships behind a feature flag, off by default, old path kept until the new one is proven.
- [ ] **Recovery**: after the dependency returns, does the system return to normal without a restart?

## When NOT to use this checklist

- Pure client-side or offline feature with no external call.
- Docs, config or style change.
