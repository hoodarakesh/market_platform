# Golden MarketSnapshots

Each `<fixture>.json` in this directory is the exact JSON produced by
`MarketIntelligenceEngine.evaluate()` on the matching YAML fixture in
`tests/fixtures/`, at the timestamp declared in
`tests/unit/test_golden_snapshots.py`.

## When a golden test fails

- **Unintended regression:** find the layer whose output shifted and fix it.
- **Intentional change (config edit, subscore tweak, new field):** regenerate
  the affected goldens with

  ```
  pytest tests/unit/test_golden_snapshots.py --update-goldens
  ```

  and land the diff **only** together with a commit message that explains
  what changed and why — the spec (§M7) makes that call-out mandatory.

## Determinism

Every layer is deterministic given the same store snapshot + config +
previous_snapshot. If two runs produce different JSON, the pipeline has
picked up an accidental wall-clock read, randomness, or set iteration
somewhere — that's a bug, not a "goldens need updating" moment.
