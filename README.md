# Watchline OR

Blind pairwise annotation of NYC landlord pairs, for building an evaluation set for Watchline's
portfolio-construction pipeline. For each pair a reviewer sees the public records side by side —
PLUTO building facts, the ACRIS deed chain, HPD registration contacts, NYS DOS filings, and a neutral
fingerprint/overlap summary — and records **SAME / DIFFERENT / INDETERMINATE** with the evidence tiers
(T1 deed chain, T2 DOS principal, T3 HPD/other filing, T4 external) and a short rationale.

The tool shows records, never conclusions: no suggested label, no score, and the queue carries no hint
of which pipeline produced a pair. A `SAME` that rests on a lone deed must pass three checks (entity
identity, successor reality, restructuring-not-sale) or it is recorded as `INDETERMINATE`.

New reviewers should read the [reviewer guide](https://claude.ai/artifact/WD6E4wrJFTEqeqotTxr5cn)
(also linked from the tool's header).

## Run (reviewers)

Everything needed ships in `snapshot/` — no database or credentials.

```bash
uv sync
scripts/serve.sh                 # http://127.0.0.1:8000/?annotator=<your-id>
scripts/serve.sh P0012           # open one pair directly
uv run python scripts/export_annotations.py > annotations_<your-id>.jsonl   # hand this back
```

Annotations are stored locally in `data/annotations.sqlite` (append-only; the latest row per
pair+annotator is exported). Schemas: `watchline_or/schema/`.

## Maintainers

```bash
# .env at the repo root (gitignored): RECORDS_DSN=postgresql://user:pw@localhost:5432/watchline
uv run --extra build python scripts/build_snapshot.py path/to/review_queue.jsonl   # -> snapshot/
cd ../owner-review && uv run python ../WatchlineOR/scripts/check_parity.py          # snapshot == Postgres
uv run --extra dev pytest
```

`snapshot/records.sqlite` is a committed build artifact (about 8 MB, public records only); rebuild it
whenever the queue changes. The snapshot dossier was checked against the Postgres original on all 512
current pairs (identical, modulo list order and NULL party names).

The queue format is `{"pair_id", "a": {"ref","name","bbls"}, "b": {...}}`; `queue.py` rejects any
line carrying a stratum, signal, pipeline decision, or label.
