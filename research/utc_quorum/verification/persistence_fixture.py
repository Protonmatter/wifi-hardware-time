"""Generated persistence controls, with separate training and future truth."""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal, localcontext, Context, ROUND_HALF_EVEN

from clock_observer import persistence as p, residual as r
from clock_observer.model import SCALE


def train(rates: list[int]) -> dict[str, p.Law]:
    def span(block: list[int]) -> r.Span:
        return r.Span(len(block) * 5 * p.SECOND, sum(block) * 5000 * SCALE, 0, 0)

    blocks = [span([v]) for v in rates]
    fit = r.learn(span(rates[:5]), span(rates), blocks, None)
    return p.models(blocks, fit.rolling, fit.adaptive)


def trial(laws: dict[str, p.Law], future: int, transient: bool = False) -> dict:
    out: dict = {"fit": {k: asdict(v) for k, v in laws.items()}}
    for h in (5, 60, 120):
        change = future * h * 1000 * SCALE
        if transient:
            with localcontext(Context(prec=75, rounding=ROUND_HALF_EVEN, traps=[])):
                change = round(future * 5000 * SCALE * (1 - (-Decimal(h) / 5).exp()))
        truth = r.Span(h * p.SECOND, change, 0, 0)
        out[f"errors_{h}_ns"] = {k: p.evaluate(truth, v).point for k, v in laws.items()}
    return out


def controls() -> dict:
    positive = train([20] * 6)
    switch = train([-20] * 5 + [10])
    cases = {
        "flat": trial(train([0] * 6), 0),
        "persistent": trial(switch, 10),
        "reversal": trial(switch, -20),
        "surprise": trial(positive, -20),
        "transient": trial(positive, 20, True),
        "contaminated": trial(train([-20, -20, 130, -170, -20, -20]), -20),
        "hidden_minus": trial(positive, -100),
        "hidden_plus": trial(positive, 100),
    }
    # Even an exact initial time and a fully predictable visible history
    # cannot rule out a change to a hidden physical clock.
    hidden = cases["hidden_minus"]["errors_5_ns"]
    if (
        hidden["adaptive"] != -600_000
        or abs(hidden["decay5"]) <= 400_000
        or cases["transient"]["errors_5_ns"]["decay5"] != 0
        or cases["persistent"]["errors_5_ns"]["adaptive"] != 0
        or cases["contaminated"]["fit"]["robust"]["initial"] != -20_000_000
    ):
        raise ArithmeticError("synthetic persistence controls")
    return dict(cases=cases, physical_events=0)
