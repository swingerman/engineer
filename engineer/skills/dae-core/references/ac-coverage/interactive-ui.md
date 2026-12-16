# Interactive UI coverage checklist

Use when a feature has a UI a human operates (not API-only). Surface as a batched
opt-in/out during discover-acs Step 3 (cross-cutting pass). Terms are defined in
`${DAE_CORE}/references/vocabulary.md`.

## Properties

- [ ] **Ambient properties**: no uncaught exception, no unhandled promise rejection, no error log, no 4xx/5xx from the app's own calls, in any reachable state.
- [ ] **Response properties**: every trigger that starts work (button, submit) is eventually followed by its result or an error, with a deadline. A spinner shown must eventually hide.
- [ ] **Invariants**: one or two always-true rules about the screen (never blank, title always present, selection always valid).

## States

- [ ] **Loading state** with what shows at 0 / 100 ms / 1 s / 10 s (perceived latency budget).
- [ ] **Empty state** that says what to do next, not just "No data".
- [ ] **Error state** with a way to retry, and what the user's input becomes.
- [ ] **Partial state**: some data loaded, some failed.
- [ ] **Graceful degradation**: each dependency named, with what the user sees when it is down.

## Responsiveness

- [ ] **Optimistic UI**, if used: the rollback on failure, and the message.
- [ ] **No layout shift** when content replaces its placeholder.
- [ ] **Forgiveness windows** (coyote time) and **input buffering** for any timing-sensitive control: window in ms, early input queued or dropped.
- [ ] **Breakpoint boundaries**: layout checked at sizes right around each media-query width, where it changes, not only at "phone" and "desktop".
- [ ] **Actionable targets**: every control is visible, enabled and not occluded by another element at the point a user would click.
- [ ] **Hover-revealed content**: anything shown on hover (menus, tooltips) is also reachable without hover (keyboard, touch).
- [ ] **Stall bound**: every flow that waits has a stall limit after which the user sees an error, not silence.
- [ ] **Double submit**: a second activation during the first is ignored or queued.

## Navigation and disclosure

- [ ] **Progressive disclosure**: what is hidden by default, and that every hidden thing is reachable.
- [ ] **Information scent**: labels predict their destination.

## Feel (only when a design bar exists; feeds the gauntlet, not the ACs)

- [ ] **Emphasis beat** (hitstop) and **impact frame** on confirming actions, durations from the design.

## When NOT to use this checklist

- API-only or CLI feature.
- Pure copy or style change with no new states or interactions.
