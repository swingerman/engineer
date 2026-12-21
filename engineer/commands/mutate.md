---
name: mutate
description: Run mutation testing to verify test quality. Uses the language's mutation framework (a committed custom tool only when the manifest opts in), runs mutations, and reports the mutation score with surviving mutants.
arguments:
  - name: ARGUMENTS
    description: Optional target path or flags (e.g., "src/auth/" to mutate only auth module)
    required: false
---

Run mutation testing on this project.

## Instructions

1. Check that both test streams are green before proceeding:
   - Run the unit tests
   - Run acceptance tests if a pipeline exists (`./run-acceptance-tests.sh`)
   - If either fails, report the failure and stop — do not mutate against a red baseline

2. Mutate only the function ids `dae_mutbudget.py scope <root> <changed functions>` prints
   (`ALL` only under `mutation.scope: all`). Before each run call
   `dae_mutbudget.py run <root> <feature-dir|fix-file> <mutant count>`; exit 4 means
   over `mutation.max_mutants`: stop and report the survivors.
2b. Run `dae_mutool.py resolve <root>` (see the `atdd-mutate` skill) and log its output. Use the framework
   it names, incrementally. Build a custom tool only if it says `"build": true`;
   it is built once, committed under `mutation-tool/`, and reused.

3. Configure the tool to:
   - Target source code only (not tests, specs, generated files, or pipeline code)
   - Exclude `generated-acceptance-tests/`, `acceptance-pipeline/`, and `specs/`
   - If `$ARGUMENTS` is provided, it may only narrow the scope: drop ids outside that path
     from the diff's changed functions (and from `select`'s output). It never adds any.

4. Run the mutation tool. On the custom-tool path, run `dae_mutmap.py select <manifest> <hashes-feed> --only <scope output>`
   (never without `--only`) and mutate only the functions it returns (differential
   mutation testing — see the `atdd-mutate` skill); on the framework path,
   enable the framework's incremental flag.

5. Report results:
   - Mutation score (percentage)
   - Total mutants, killed, survived
   - List each surviving mutant with: file, line, mutation description
   - Assessment: strong (90%+), moderate (70-89%), or weak (<70%)
   - On the custom-tool path, run `dae_mutmap.py update` to refresh
     `mutation-manifest.json`; combine fresh results with cached entries for
     unchanged functions

6. Ask whether to proceed with killing surviving mutants (invoke `/engineer:kill-mutants`)
