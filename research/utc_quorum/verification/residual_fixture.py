"""Prespecified B14.2 trajectories. Only the evaluator sees the future."""

from __future__ import annotations

from dataclasses import asdict
from fractions import Fraction

from clock_observer import application as app, residual as r, residual_series as rs
from clock_observer.model import Model, NS, SCALE, Observation


def exact(seconds: int, ppm: int) -> r.Span:
    return r.Span(seconds * NS * SCALE, seconds * ppm * 1000 * SCALE, 0, 0)


def train(slow: int, fast: int) -> r.Forecast:
    """Thirty initial seconds at slow, then 25 slow seconds and five fast."""
    fixed = r.learn(exact(25, slow), exact(30, slow), [exact(5, slow)] * 6, None)
    a, b = exact(25, slow), exact(5, fast)
    full = r.Span(a.duration + b.duration, a.movement + b.movement, 0, 0)
    return r.learn(a, full, [exact(5, slow)] * 5 + [b], fixed.frozen)


def score(fit: r.Forecast, truth: int) -> dict:
    """Exact shared start. Guard comparison is purely numerical."""
    horizons = []
    for h in r.HORIZONS:
        target = exact(h, truth)
        errors = {k: target.score(v).point for k, v in fit.rates().items()}
        proposed = r.aged(r.START, h * NS, fit.allowance)
        original = app.guard(r.START, Fraction(fit.adaptive, r.PPT), h * NS)
        horizons.append(
            dict(
                seconds=h,
                error_ns=errors,
                proposed_guard_ns=proposed,
                proposed_within_cap=proposed <= app.CAP,
                actual_within_proposal=abs(errors["adaptive"]) <= proposed,
                original_guard_ns=original,
                live_budget_available=original <= app.CAP,
                live_release=False,
            )
        )
    difference = abs(truth * 1_000_000 - fit.adaptive)
    return dict(
        forecast=asdict(fit),
        truth_ppm=truth,
        horizons=horizons,
        first_invalid_ns=r.deadline(r.START, fit.allowance),
        first_outside_cap_ns=app.CAP * r.PPT // difference + 1 if difference else None,
    )


def changing_adjustment() -> dict:
    # 25 us before the post-cut change can affect the integral. At 40 ppm
    # this is exactly one ns. Deliberately no unmodeled motion here.
    cut = 124

    def series(change: bool) -> rs.Series:
        m = Model()
        rows = []
        labels = []
        for i in range(cut + 21):
            t = NS + i * (NS // 4)
            active = change and i >= cut
            elapsed = max(0, (i - cut) * (NS // 4) - 25_000)
            wall = 10**18 + t + (elapsed // 25_000 if active else 0)
            obs = Observation(
                i,
                ((t, t, wall),),
                t + 100,
                t + 25_000,
                10**6,
                10**6 + 40 * int(active),
                False,
                "ac",
                t,
                0,
                None,
            )
            labels.append(m.push(obs).epoch)
            rows.append(obs)
        return rs.windows(rows, labels, 4, len(rows), 4)

    before = rs.prepare(series(False))[cut]
    after = series(True)
    decision = rs.prepare(after)[cut]
    sample = after.span(cut, cut + 20)
    if sample.raw is None:
        raise ArithmeticError("generated wall absent")
    return dict(
        same_forecast=before == decision,
        open_ns=sample.raw.score(decision.adjustment + decision.fit.adaptive).point,
        assisted_ns=sample.signal.score(decision.fit.adaptive).point,
    )


def controls() -> dict:
    stable, negative, shift = train(20, 20), train(-20, -20), train(-20, 10)
    cases = {
        "stable": score(stable, 20),
        "negative": score(negative, -20),
        "persistent": score(shift, 10),
        "reversal": score(shift, -20),
        "surprise": score(stable, -20),
        "hidden_minus": score(stable, -100),
        "hidden_plus": score(stable, 100),
    }
    adjust = changing_adjustment()
    if (
        cases["hidden_minus"]["forecast"] != cases["hidden_plus"]["forecast"]
        or cases["hidden_minus"]["horizons"][0]["error_ns"]["adaptive"] != -600_000
        or cases["hidden_plus"]["horizons"][0]["error_ns"]["adaptive"] != 400_000
        or adjust != dict(same_forecast=True, open_ns=199_999, assisted_ns=0)
        or not shift.switched
        or stable.switched
        or shift.adaptive != 10_000_000
    ):
        raise ArithmeticError("unexpected synthetic behavior")
    return dict(cases=cases, adjustment=adjust)
