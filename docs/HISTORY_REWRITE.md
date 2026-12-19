# History rewrite before publication

The history of this repository was rewritten once, on 2026-12-19, before it was published. **Commit hashes cited in the documents, notebooks and result files are the old ones.** They were left as written; use the table below to find the commit.

## Why

- A local coding-session transcript and an error log had been committed in the first commit and deleted a few commits later, so both were still in the history. They contained a local user name and local paths.
- Two early versions of `notebooks/01_baseline_validation.ipynb` had one such path in a cell output.
- The author and committer email was replaced with a GitHub noreply address.

## What changed

- The two files were removed from every commit.
- In the two notebook versions, the user's home-directory prefix was replaced with `<user>`.
- Author and committer emails were replaced. Names, author dates, commit dates, commit order, parent links and the number of commits (103) are unchanged; no commit was dropped.
- Commit hashes quoted inside commit messages were updated by `git filter-repo`.

## What was checked

- The 15 frozen object ids in section 2 of [`M7_PROTOCOL.md`](M7_PROTOCOL.md) are unchanged, and so is the `src/ran_sim` tree at the frozen commit.
- The `m5-validated` tag has the same tree as before.
- Every file at the tip of `master` has the same content as before the rewrite, including [`m7/heldout.json`](m7/heldout.json).
- Each protocol is still in history before its results. The Milestone 4 confirmation protocol and its unexecuted notebook share one commit, as that protocol states; the results are in a later commit.

The rewrite changes commit ids, so the dates and order above can be checked only against this history: the old ids are no longer present in it.

## Old to new

| Old | New | Commit | Cited in |
|---|---|---|---|
| `c015f00` | `61db537` | feat(detect): hour-resolved step sharpness and within-hour load coupling | `docs/M4_CONFIRMATION_PROTOCOL.md` |
| `8fb1fba` | `fc58bb9` | feat(detect): freeze rules_v1 after tuning on seeds 1-10 | `docs/DECISIONS.md`, `docs/M5_DIAGNOSIS.md`, `docs/m5/validate.json`, `notebooks/06_rules_detector.ipynb` |
| `d3019e4` | `8f63e83` | eval(m5): results of the single validation run on seeds 11-20, unmodified | `docs/DECISIONS.md`, `notebooks/06_rules_detector.ipynb` |
| `81eaa61` (tag `m5-validated`) | `ddc8905` | docs(m5): results notebook, README and decisions after the validation run | not cited in a tracked file |
| `94fb61d` | `7a09971` | fix(sim): m4_mixed places as many coverage holes as fit | `docs/M5B_RESULTS.md`, `docs/m5b/eval_published.json`, `docs/m5b/validate.json` |
| `bce4b66` | `982c88d` | docs(m7): plan for the held-out evaluation | `docs/M7_PROTOCOL.md`, `src/ran_eval/m7.py` |
| `3123178` | `93c9fe6` | fix(m7): lint and type errors | `docs/m7/rehearsal_a.json` |
| `421f9ab` | `52546d7` | docs(m7): rehearsal results and reference hashes; the run commit | `docs/DECISIONS.md`, `docs/M7_RESULTS.md`, `docs/m7/eval_published.json`, `docs/m7/heldout.json`, `tests/test_m7_explore.py` |
| `7ba1b7e` | `9644a8b` | docs(m7): held-out results, unmodified | not cited in a tracked file |
