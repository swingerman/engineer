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
| enabled action | an action that is possible in the current state | "Which actions are enabled here?" A state with none and no result reached is a dead end (deadlock). A generator must offer only enabled actions | TLA+; spec |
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
| golden test | saves known-good output and checks later output still matches | freeze it before a refactor of anything with rich output; review a changed golden as a behavior change, never auto-update | `refine` (CP6) |
| flaky | passes and fails on the same code | quarantine with an owner and a date, never retry-until-green | `verifier` (CP7) |

## Reliability (CP2 ACs, CP4 plan, CP8)

| Term | Means | Check it triggers | Where |
|---|---|---|---|
| resource leak | a measure (heap, DOM nodes, event listeners) grows past a limit across a sliding window of activity | state metric, limit and window: "≤ N more nodes after any 60 s of use". A leak is a property, not a hunch | AC; CP8 exploration |
| blast radius | what else breaks, and for whom, when this fails or changes | "List who is affected, and cap it: per-tenant, per-region, per-flag?" | plan; `fix` |
| timeout budget | one deadline split across a call chain | "Does each hop's timeout fit inside its caller's?" | plan; TLA+ if retried |
| retry storm | retries from many callers multiply load on a struggling dependency | "Backoff (wait longer after each failure) with jitter (randomness, so clients do not retry together), a retry cap and a retry budget?" | plan; TLA+ |
| backpressure | a slow consumer slows or refuses the producer instead of buffering without bound | "What is the queue bound, and what happens when it is full: block, drop or reject?" | plan; AC |
| load shedding | refusing some work on purpose to keep serving the rest | "Which work is dropped first, and what does the caller see?" | AC |
| circuit breaker | stop calling a failing dependency, probe to recover | "Open, half-open and closed states, thresholds, and the user-visible fallback" | plan; TLA+ (state machine) |
| bulkhead | separate resource pools so one failure cannot drain the others | "Which pools are shared that need not be?" | plan |
| SLO | a target for a user-visible measure over a window | "Which measure, which window, and where is it observed?" Never "fast" or "reliable" | AC |
| idempotency key | caller-supplied id that makes a retried write safe | "Where is the key stored, and for how long?" | plan; see Concurrency |

## Properties and exploration (CP2 ACs, CP3 specs, CP8)

From property-based UI testing (Bombadil, antithesishq/bombadil), which states
UI correctness as temporal formulas over a trace of observed states.

| Term | Means | Check it triggers | Where |
|---|---|---|---|
| property-based test | checks a rule against many generated inputs, not a few hand-picked examples | "Name the rule; the generator supplies the cases." For pure logic, sort/parse/round-trip rules | spec; CP8 |
| property | a rule that must hold in general, not for one example | "Can this AC be phrased as a rule over any sequence of actions, not one scenario?" | AC; spec |
| invariant (`always`) | true in every state | one per feature: "never a blank screen", "total never negative" | AC; TLA+ safety |
| response property (`eventually`, "leads-to") | a trigger is eventually followed by a result | "Pressed → spinner shown and eventually hidden": state the trigger, the result and a deadline | AC; TLA+ liveness |
| bounded response (`eventually … within`) | a response with a deadline: the result must come within N ms, not just someday | "What is N?" An unbounded eventually can never be falsified by a finite run | AC; perceived latency budget |
| ambient property | a free invariant every surface should satisfy | no uncaught exception, no unhandled rejection, no 4xx/5xx, no error log. Needs no feature knowledge | `interactive-ui.md`; CP7 |
| observable state (extractor) | the part of state a property is allowed to read | "What can a test see?" A property over something unobservable is not a property | spec; critic |
| swarm testing | each run leaves out a random subset of action types, so rare combinations get exercised instead of being drowned by common actions | when exploring, vary which actions are enabled per run, not only their order | CP8 exploration |
| state fingerprint (state key) | what the test treats as "the same state" | "What makes two states identical?" Too fine and nothing repeats; too coarse and real differences hide | spec; exploration |
| stall timeout | the app produces no event for too long, so the run calls it hung | every flow gets a stall bound; a silent hang is a violation, not a slow pass | AC; CP7 |
| state-space exploration (fuzzing) | choose actions at random or systematically, check properties each step | CP8 candidate for UIs where scenario specs cover the happy path only | `refinement-advisor` |
| counterexample trace | the exact action sequence that violated a property | every violation reports its trace, never just the symptom | CP7; `fix` |
| delta debugging (ddmin) | shrink by deleting chunks of decreasing size and keeping any smaller sequence that still fails | shrink a failing trace or a failing input the same way; consecutive waits count as one, since a wait takes a varying number of states | `fix` Step 2 |
| shrinking | reduce a failing trace to a minimal one that still fails | reduce before diagnosing; the shortest trace is the repro | `fix` Steps 2–3 |
| deterministic replay | the same trace reaches the same state again | a bug without a replayable trace is not yet reproduced; if replay diverges, it is flaky | `fix`; CP7 |
| reproduction rate | the share of replays that reproduce the failure; low means flaky | estimate it first, then demand enough clean runs to beat it: at 30% repro, three greens prove nothing | `fix`; CP7 |
| calibration | measure how often a failure reproduces before trusting a fix | run the repro N times before and after; one green run proves nothing | `fix` |

## Design and delivery (CP4 plan, CP5 slices, CP6 refine)

From "words that turn AI slop into production code" (@vineerpasam, Dec 2026):
each term names a failure an agent produces by default and the shape that
prevents it.

| Term | Means | Check it triggers | Where |
|---|---|---|---|
| tracer bullet | the thinnest path that works end to end, before anything is polished | "Is slice 1 one thin path through every layer, or one whole layer?" Layers built whole rarely fit | plan Phasing; CP5 slice 1 |
| deep module | a small interface hiding a lot of work | "How many things must a caller learn?" Many tiny wrappers, each doing almost nothing, is the defect | `reviewer` quality lens |
| guard clause | check the bad case at the top and exit | "Is the main path flat?" Deep nesting of conditions is the defect | `reviewer` quality lens |
| seam | a place where one part can be swapped without editing the code around it | "Where do tests plug in a fake?" Code calling a real service directly cannot be tested safely | plan Test strategy |
| feature flag | ships code switched off, to turn on later for some or all users | "Is the replacement of working behavior flagged, off by default, with the old path kept?" | plan; `ac-coverage/reliability.md` |
| single source of truth | each fact lives in exactly one place | "Where is this value defined? Everything else reads it." Copies drift, then disagree | plan Architecture; `consistency-check` |

## Adding a term

It must name the check it triggers and the place DAE reads it. If you cannot
fill both columns, it is jargon, not vocabulary.
