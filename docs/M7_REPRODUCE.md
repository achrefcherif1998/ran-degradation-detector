# Reproducing the Milestone 7 run

Results: [`M7_RESULTS.md`](M7_RESULTS.md). That file is generated, so this note is kept beside it.

The detector has changed since (Milestone 8), so work from the run commit: `52546d7` in this repository (`421f9ab` in the documents, see [`HISTORY_REWRITE.md`](HISTORY_REWRITE.md)).

```bash
git worktree add ../ran-m7 52546d7
cd ../ran-m7
python -m ran_eval.m7 rehearse-a   # arm A on seeds 1-10; needs no held-out seed
```

`rehearse-a` rewrites `docs/m7/rehearsal_a.json` and `reference_sha256.txt` in that worktree; compare them with the committed ones. The held-out seeds are spent and the run is not repeated. Hashes were recorded on Windows; on Linux some floating-point values differ in the last bit ([`DECISIONS.md`](DECISIONS.md)).
