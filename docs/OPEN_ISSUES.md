# Open issues (for follow-up review)

Status after merge of `cursor/review-feedback-round2`. Written so a reviewer (e.g. Claude) can see remaining gaps on GitHub without digging through agent chats.

See also: `docs/REVIEW_ROUND2.md`, `docs/phase3_optimizer_notes.md`, `CHANGELOG.md`.

> **Branch `claude/open-issues`:** O1–O7 addressed, O8 partially (needs a `workflow_dispatch`
> run). Per-item results, numbers and the bugs found on the way: [`REVIEW_CLAUDE.md`](REVIEW_CLAUDE.md).
> Status tags below (`[claude: …]`) refer to that branch.

## Still open / incomplete

### O1 — Full cProfile for `kraft_3000_1500` (review round 2 #4) `[claude: done]`
The beam-prune bookkeeping was simplified, but the **top-15 cumulative cProfile table was never pasted** into `docs/phase3_optimizer_notes.md` because the profiling subagent was stopped mid-run.

**Ask:** Run `cProfile` on EU `kraft_3000_1500` (beam 500), paste top 15 by cumulative time, confirm whether `_beam_prune` / feasibility / target building dominates, and fix the real hotspot if it is still O(n²) over `beam*25` candidates.

### O2 — Round-2 stage-3 cost on large runs `[claude: done — 365 s → 2.7 s]`
After three-stage 2-pack feasibility, `kraft_3000_1500` reported **~189 s** wall time with **5612** stage-3 DP hits (`docs/phase3_optimizer_notes.md`). Existing golden tempos did not rise.

**Ask:** Reduce stage-3 frequency or speed (better memoization, coarser DP, or smarter legacy repair so the gap case is rarer) without reintroducing false negatives. Re-benchmark and update the notes.

### O3 — 3+ pack types still heuristic above 14 packs `[claude: done — exact Hall + BnB]`
`_cover_many_pack_types` remains a greedy heuristic when total usable packs > 14. Brute force covers only tiny inventories. GUI/meta warn via `feasibility_heuristic`.

**Ask:** Exact small BnB/ILP for modest 3+ instances, or document the limitation more loudly in the Result text always (not only when the flag trips).

### O4 — Legacy vs exact tempo delta still ~0 on measured cases `[claude: done — 0 false negatives in practice]`
Small goldens (`kraft_60_40`, `kraft_90_30`, `kraft_60_40_loose`) and large goldens showed **no tempo gain** vs legacy in the recorded table. The dict-order false-negative is fixed for the counterexample, but we did **not** demonstrate a real golden tempo increase from exactness.

**Ask:** Construct (or search for) a production-like inventory where legacy returns False and stage-3 returns True, and show the optimizer tempo before/after. If none exists in practice, say so explicitly in the notes.

### O5 — `verify_solution` coverage edges `[claude: done — raw-SQL verifier]`
Independent demand recompute landed (`tests/verify_solution.py`), including Teamarbeit. Possible gaps:
- Multi-option non-geist systems (rare) may need richer alternative handling.
- Joint Amulette % vs Schriftsteine interaction should stay audited against summaries.

**Ask:** Spot-check a midgame golden manually against SQL costs; extend verifier if a hole is found.

### O6 — GUI structure debt `[claude: done — TempoOptimizerApp, needs Windows smoke]`
`build_gui` is still one large function (Phase 2 asked for a class with per-page methods). Round-2 Session work fixed a real bug (`pack_type_options` was incorrectly indented under the tkinter early-return and never assigned).

**Ask:** Split into `TempoOptimizerApp` when touching the GUI next.

### O7 — Data loader layout `[claude: done — also fixes --use-mysql]`
`tempo_calc/data/sqlite_loader.py` / `mysql_loader.py` are still thin re-exports; most logic lives in `data/__init__.py`.

**Ask:** Finish the file split when convenient (no behaviour change).

### O8 — Windows `.ico` / frozen path smoke `[claude: workflow_dispatch added]`
`--self-test OUTFILE` and CI smoke were added. Not verified end-to-end on a real Windows runner in this environment beyond workflow edits.

**Ask:** Confirm the tag `build-exe` job passes on GitHub Actions and the self-test artifact looks sane.

## Explicitly closed in round 2 (do not re-open without evidence)

| Item | Note |
|------|------|
| 2-pack three-stage path | `29e8325` |
| Small goldens + notes table | `1ae0027` |
| Independent verify_solution | `7904ad2` |
| Label reasons (beam vs heuristic) | `_format_optimality_label` + tests |
| `--self-test` | `dc7dfd5` |
| Session / remove models globals mirroring | `a670c7e`, `81419de` |
| Unseal marks = 250 | intentional; integrity test asserts it |

## How to re-check quickly

```bat
python -m pytest tests/ -q
python -m ruff check .
python -m mypy
python power_pack_optimizer.py --self-test self_test_out.txt
```
