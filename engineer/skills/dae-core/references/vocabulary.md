# Vocabulary — precise terms that change what an agent checks

A term is here only if naming it changes a question asked, an invariant stated
or a bar graded. Use the term in ACs, plans, critic gaps and invariants instead
of a vague phrase ("feels laggy", "must not hang"). Each row: what it means,
the check it triggers, where DAE uses it.

## Interaction feel (CP2 ACs, CP5 gauntlet bar)

| Term | Means | Check it triggers | Where |
|---|---|---|---|
| coyote time | a grace window after leaving a valid state (ledge, hover, drop target) in which the action still succeeds | "What is the forgiveness window, in ms? Input just outside it: accepted or refused?" | AC; `ac-coverage/interactive-ui.md` |
| input buffering | an input pressed slightly early is remembered and fires when it becomes legal | "Is early input queued, dropped or an error? For how long?" | AC |
| hitstop | a brief freeze on impact that sells weight | "Does a confirming action have an emphasis beat, and how long?" | gauntlet axis |
| impact frame | the single frame/state that carries the emphasis (flash, squash, shake) | "Is there one distinct frame at the moment of effect, visible in the capture?" | gauntlet axis |
| juice | feedback layered on an action beyond its state change | only as a gauntlet axis, never an AC unless the bar shows it | gauntlet bar |

## Perceived performance and UX (CP2 ACs, CP5 gauntlet bar)

| Term | Means | Check it triggers | Where |
|---|---|---|---|
| perceived latency | how long it feels, not how long it takes | "What shows at 0, 100 ms, 1 s, 10 s?" Budget per threshold, not one number | AC |
| optimistic UI | show the success state before the server confirms | "On failure: rollback, message, and what the user's input becomes?" | AC; spec the failure path first |
| skeleton / placeholder | a shape of the content while loading | "Layout shift when real content arrives?" | gauntlet axis |
| progressive disclosure | show the common case, reveal the rest on demand | "What is hidden by default, and is every hidden thing reachable?" | AC; critic gap |
| information scent | how well a label predicts what is behind it | "Could a user predict the destination from the label alone?" | critic gap |
| graceful degradation | reduced function when a dependency fails, not a blank | "Name each dependency and what the user sees when it is down." | AC; plan |
| empty / loading / error / partial state | the four states besides "happy" | one AC per state, or an explicit out-of-scope | AC |

## Concurrency and formal (CP8; `refinement-advisor` reads this)

| Term | Means | Check it triggers | Tool |
|---|---|---|---|
| safety | nothing bad ever happens | an invariant over every reachable state | TLA+ (finite) / Lean (all inputs) |
| liveness | something good eventually happens | a temporal property (`<>`, leads-to) with a fairness assumption stated | TLA+ |
| deadlock freedom | some action is always enabled until done | TLC deadlock check on the model | TLA+ |
| starvation | one participant never gets its turn | liveness under weak or strong fairness; say which | TLA+ |
| linearizability | each operation appears to take effect at one instant between call and return | check recorded histories against the sequential spec | TLA+ |
| atomicity | a multi-step change is all-or-nothing, including on crash | interleave a crash at every step | TLA+ |
| idempotency | repeating a call has the effect of one call | run each action twice in the model; invariant unchanged | TLA+ / test |
| exactly-once | at-least-once delivery plus idempotent handling, never magic | name the dedup key and where it is stored | plan; TLA+ |

## Test quality (CP3 specs, CP7, CP8)

| Term | Means | Check it triggers | Where |
|---|---|---|---|
| vacuously true | passes because nothing exercised the condition | mutate the guarded code; the test must fail | spec-guardian; mutation; TLA+ model check |
| oracle problem | the test cannot know the right answer | name the oracle: spec, reference impl, property, human | CP3 |
| characterization test | pins what code does today, not what it should do | label it, never present it as an AC | `refine` (CP6) |
| flaky | passes and fails on the same code | quarantine with an owner and a date, never retry-until-green | `verifier` (CP7) |

## Reliability (CP2 ACs, CP4 plan, CP8)

| Term | Means | Check it triggers | Where |
|---|---|---|---|
| blast radius | what else breaks, and for whom, when this fails or changes | "List who is affected, and cap it: per-tenant, per-region, per-flag?" | plan; `fix` |
| timeout budget | one deadline split across a call chain | "Does each hop's timeout fit inside its caller's?" | plan; TLA+ if retried |
| retry storm | retries from many callers multiply load on a struggling dependency | "Backoff with jitter, a retry cap, and a retry budget?" | plan; TLA+ |
| backpressure | a slow consumer slows or refuses the producer instead of buffering without bound | "What is the queue bound, and what happens when it is full: block, drop or reject?" | plan; AC |
| load shedding | refusing some work on purpose to keep serving the rest | "Which work is dropped first, and what does the caller see?" | AC |
| circuit breaker | stop calling a failing dependency, probe to recover | "Open, half-open and closed states, thresholds, and the user-visible fallback" | plan; TLA+ (state machine) |
| bulkhead | separate resource pools so one failure cannot drain the others | "Which pools are shared that need not be?" | plan |
| SLO | a target for a user-visible measure over a window | "Which measure, which window, and where is it observed?" Never "fast" or "reliable" | AC |
| idempotency key | caller-supplied id that makes a retried write safe | "Where is the key stored, and for how long?" | plan; see Concurrency |

## Adding a term

It must name the check it triggers and the place DAE reads it. If you cannot
fill both columns, it is jargon, not vocabulary.
