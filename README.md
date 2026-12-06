# Undervisited Radar — Rank the Next Roblox Breakout

[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/Riodisyaaa/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/Riodisyaaa/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

Entry for the [Undervisited Radar bounty](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4): given a snapshot of Roblox games, rank the undervisited ones (under 25,000 visits) most likely to reach 100,000 visits within 30 days.

## How it works

`main.py` (Python 3.13, standard library only) reads a snapshot from `/input/<id>.in` and writes `{"ranked": [...]}` to `/output/<id>.out`.

1. **Week kind from platform drift.** The platform's total daily visits over the last 3 and 7 days are compared with the first 3 and 7 days. Below the drift gate the week is a no-breakout week, so the answer is the empty list — the only passing answer on such a week.
2. **Per-game breakout z-score.** Each game's 14 daily counts are spike-capped and fitted with a log-linear trend over the days since release, weighted by staying power (favorites share and session length). The game needs a certain daily growth rate to reach 100,000 visits from its recent level; the margin between its estimated trend and that required rate, divided by the trend's standard error (far larger for a 2-day history than a 14-day one), is its score.
3. **List length from expected score.** Z-scores map to rough breakout probabilities, giving an expected breakout count; the list length (2–10) is the one that maximises the expected DCG-style score, so quiet weeks get a short list and viral weeks get a full one.

Deterministic: no randomness, no network, no clock. Each case runs in milliseconds, far under the 2-second cap.

## Verification

On the 13 public examples the entry passes all 13 at the 0.4 bar (the brief's example scores 1.0, and all three no-breakout weeks return the empty list). Run it with `python3 main.py <input> <output>` and score the answer with the kit checker.
