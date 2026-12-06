#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

For one snapshot (240-340 games, 14 daily visit counts each) this program
picks the eligible games (visits < 25,000) most likely to reach 100,000
total visits within the next 30 days, likeliest first, at most 10.

Method, in three parts:

1. Week kind from platform drift.  The whole platform's daily visits are
   compared between the last few days and the first few days of the
   snapshot window.  In a no-breakout week the platform is flat or
   falling, so the drift ratio sits near 1.0; in a breakout week it is
   clearly above it.  Below the gate the answer is the empty list, which
   is the only passing answer on a no-breakout week.

2. Per-game breakout evidence as a z-score.  Each game's daily counts are
   spike-capped (a single viral day must not drive the trend) and fitted
   with a log-linear trend over the days since its release.  The trend
   slope is shrunk for short histories and weighted by staying power
   (favorites share and session length).  From the game's recent daily
   level we compute the daily log-growth rate it *needs* to reach
   100,000 visits in 30 days; the margin between the estimated slope and
   the required slope, divided by the slope's standard error (which is
   much larger for a 2-day history than for a 14-day one), is the
   z-score.  A game with a modest but precisely measured trend that only
   needs a little growth outranks a 2-day-old launch with a wild slope.

3. List length from expected score.  The z-scores map to rough breakout
   probabilities (calibrated on the public practice snapshots: a z above
   5 breaks out about half the time, a z above 8 about three quarters),
   giving an expected breakout count.  The list length (2, 3, 4, 6, 8 or
   10) is the one that maximises the expected DCG-style score, so quiet
   weeks get a short list and viral weeks get a full one: extra picks
   past the breakout count only dilute the score.

Standard library only.  Deterministic: no randomness, no wall-clock,
ties broken by game id.
"""

import glob
import json
import math
import os
import statistics
import sys

TARGET_VISITS = 100000
ELIGIBLE_MAX = 25000
DAYS_AHEAD = 30
DRIFT_GATE = 1.10
SMALL_RECENT = 120.0


def spike_cap(values):
    """Cap each daily count at twice the median of the nonzero days."""
    nonzero = [v for v in values if v > 0]
    if not nonzero:
        return list(values)
    cap = 2.0 * statistics.median(nonzero)
    return [min(v, cap) for v in values]


def log_linear_trend(xs, ys):
    """Least-squares slope/intercept of ys on xs; also the residual noise.

    Returns (slope, sigma, sxx) where sigma is the residual standard
    deviation of the fit and sxx the spread of the x values.
    """
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return 0.0, 0.25, 0.0
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    if n >= 3:
        resid = [y - (my + slope * (x - mx)) for x, y in zip(xs, ys)]
        var = sum(r * r for r in resid) / (n - 2)
        sigma = math.sqrt(var) if var > 0 else 0.10
    else:
        # Two points or fewer: the slope is a guess, treat it as noisy.
        sigma = 0.25
    sigma = max(0.10, min(sigma, 0.50))
    return slope, sigma, sxx


def game_zscore(game):
    """Breakout z-score for one eligible game; higher means likelier."""
    daily = game["daily_visits"]
    n = len(daily)
    if n == 0:
        return -99.0, 0.0
    # Days before release are zeros and carry no trend information.
    age = max(1, game.get("days_since_release", n))
    real = daily[max(0, n - age):]
    if not real:
        real = list(daily)
    m = len(real)
    capped = spike_cap(real)
    xs = list(range(m))
    ys = [math.log(v + 1) for v in capped]
    slope, sigma, sxx = log_linear_trend(xs, ys)
    se = sigma / math.sqrt(sxx) if sxx else 1.0

    # Recent daily level: mean of the last three capped days.
    recent = sum(capped[-3:]) / min(3, m)
    if recent <= 0:
        return -99.0, 0.0

    # Short histories are shrunk toward no trend; extreme slopes are cut.
    slope_adj = slope * (m / (m + 2.0))
    slope_adj = max(-0.05, min(slope_adj, 0.25))

    # Staying power: favorites share and session length versus typical.
    visits = game["visits"]
    fav = game["favorites"] / visits if visits else 0.0
    sess = game.get("avg_session_min", 0.0) or 0.0
    stay = 1.0 + 3.0 * (fav - 0.05) + 0.02 * (sess - 13.0)
    stay = max(0.7, min(stay, 1.35))
    slope_eff = slope_adj * stay

    # Daily log-growth rate the game needs to reach the target in 30 days
    # if it kept growing exponentially from its recent level.
    need = (TARGET_VISITS - visits) / (DAYS_AHEAD * recent)
    required = math.log(max(1.0, need)) / DAYS_AHEAD

    z = (slope_eff - required) / se
    # A game under ~120 visits a day would need implausible sustained
    # growth to reach the target; discount it regardless of its slope.
    if recent < SMALL_RECENT:
        z -= 2.0
    return z, recent


def breakout_probability(z):
    """Rough P(breakout) for a z-score, calibrated on the practice weeks."""
    if z < 0:
        return 0.01
    if z < 1:
        return 0.045
    if z < 2:
        return 0.09
    if z < 3:
        return 0.17
    if z < 5:
        return 0.14
    if z < 8:
        return 0.53
    if z < 12:
        return 0.77
    return 0.90


def platform_drift(games, last):
    """Total daily visits in the last `last` days over the first `last`.

    Computed over every game in the snapshot (established games included),
    so it measures the platform's direction, not any single game's luck.
    """
    if not games:
        return 1.0
    n = min(len(g["daily_visits"]) for g in games)
    h = min(last, n // 2)
    if h <= 0:
        return 1.0
    first = sum(sum(g["daily_visits"][:h]) for g in games)
    second = sum(sum(g["daily_visits"][-h:]) for g in games)
    return second / first if first else 1.0


def choose_list_length(ranked_z):
    """List length maximising the expected DCG-style score.

    ranked_z is the (game_id, z) list in rank order.  Each game's z maps
    to a breakout probability; the expected score of a list of length L
    is the probability-weighted DCG of its picks divided by the DCG over
    max(L, expected breakout count) ranks.
    """
    probs = [breakout_probability(z) for _, z in ranked_z]
    expected_breakouts = sum(probs)
    weights = [1.0 / math.log2(i + 2) for i in range(10)]
    best_length, best_value = 0, 0.0
    for length in (2, 3, 4, 6, 8, 10):
        top = probs[:length]
        numerator = sum(p * w for p, w in zip(top, weights))
        denom_n = max(length, min(max(1, round(expected_breakouts)), 10))
        denominator = sum(weights[:denom_n])
        value = numerator / denominator if denominator else 0.0
        if value > best_value:
            best_value, best_length = value, length
    return best_length


def rank_snapshot(snapshot):
    """Return the ranked list of game ids for one snapshot dict."""
    games = snapshot.get("games", [])
    if not games:
        return []
    # No-breakout week?  The drift gate is the average of the 3-day and
    # 7-day platform drift; practice weeks separate cleanly at 1.10.
    gate = (platform_drift(games, 3) + platform_drift(games, 7)) / 2.0
    if gate < DRIFT_GATE:
        return []
    scored = []
    for game in games:
        if game["visits"] >= ELIGIBLE_MAX:
            continue
        z, _recent = game_zscore(game)
        scored.append((game["id"], z))
    # Likeliest first; game id breaks ties so the order is deterministic.
    scored.sort(key=lambda item: (-item[1], item[0]))
    length = choose_list_length(scored)
    return [game_id for game_id, _z in scored[:length]]


def solve_file(input_path, output_path):
    with open(input_path, "r", encoding="utf-8") as f:
        snapshot = json.load(f)
    ranked = rank_snapshot(snapshot)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ranked": ranked}) + "\n")


def main(argv):
    if len(argv) >= 3:
        # Called with explicit input and output paths.
        solve_file(argv[1], argv[2])
        return 0
    if len(argv) == 2:
        # Called with a case id: /input/<id>.in -> /output/<id>.out.
        case_id = argv[1]
        solve_file(os.path.join("/input", case_id + ".in"),
                   os.path.join("/output", case_id + ".out"))
        return 0
    # No arguments: solve every snapshot mounted under /input.
    for input_path in sorted(glob.glob("/input/*.in")):
        case_id = os.path.splitext(os.path.basename(input_path))[0]
        solve_file(input_path, os.path.join("/output", case_id + ".out"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
