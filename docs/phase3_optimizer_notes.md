# Phase 3 optimizer notes

## Golden tempo before → after (beam 500, default)

| Case | Before | After |
|------|--------|-------|
| zero_packs | 0.0 | 0.0 |
| kraft1_400 | 3894.5 | 3975.0 |
| kraft2_400 | 3904.5 | 3983.0 |
| kraft_400_200 | 4926.5 | 5033.5 |
| kraft_3000_1500 | 16519.0 | 16578.0 |
| midgame_levels_400_100 | 3614.0 | 3682.5 |
| teamarbeit_roster | 2903.0 | 2949.5 |
| loose_items | 1617.5 | 1666.2 |
| custom_third_pack | 3023.5 (packs_used=0) | 2978.0 (packs_used=230) |

Regenerated in `tests/fixtures/golden_scenarios.json`.

## Timing (`time.perf_counter`)

`kraft_3000_1500` (3000/1500 packs, beam 500):

| Stage | Wall time (this agent env) |
|-------|----------------------------|
| Before yield-cache reuse (post Phase 3 feasibility) | ~24.5s |
| After P3#13 shared yield cache per optimize run | ~24.35s (agent env, 2026-11-28) |

## Gaps

- 3+ pack types with large inventories still use the greedy `_cover_many_pack_types` coverer for feasibility (brute force up to 14 total packs). GUI warns when that heuristic path applies.
- Beam width above ~5000 on large EU cases is very slow (prefilter cap `beam_width * 25` on pareto candidates).