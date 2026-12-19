"""B14.19B. Conditional event identity, placement and 100 ns coverage. No I/O."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction as F
from itertools import groupby, pairwise, product

from . import correction_motion as motion
from . import event_evidence18 as evidence
from .clock_closure import number
from .current_projection import HZ, TICK, US
from .joint_replay import Window
from .station_handoff import require

PS = 10**12
PERIOD = HZ // 2
RATES = (
    ("nominal", 0, 0),
    ("unknown", -200, 200),
    ("minus_cap", -200, -200),
    ("plus_cap", 200, 200),
)


@dataclass(frozen=True)
class Edge:
    """Generated hardware identity. Every value belongs to the same physical TX."""

    challenge: int
    frame: int
    attempt: int
    link: int
    bank: int
    epoch: int
    sequence: int
    direction: str = "tx"


@dataclass(frozen=True)
class Proof:
    """Injected evidence, all times and uncertainties in mapped host ps."""

    expected: Edge
    latch: Edge
    observed: tuple[Edge, ...]
    word: int
    issued: int
    lower: int
    upper: int
    receipt: int
    reference: int
    reference_ready: int
    valid_from: int
    expiry: int
    mapping_ready: int
    use: int
    path_min: int
    path_max: int
    calibration: int
    bias: int
    source: str = "independent_recorder"
    plane: str = "calibrated_tx_pickup"


def admit(records: Sequence[Proof]) -> list[tuple[int, int]]:
    """Audit one complete, ordered ledger. Fail closed before returning brackets."""
    require(bool(records), "missing ledger")
    seen: set[int] = set()
    epoch = sequence = last_issue = last_word = -1
    domain = (-1, -1)
    out = []
    for x in records:
        require(isinstance(x, Proof) and type(x.observed) is tuple, "ledger shape")
        e = x.expected
        for identity in (e, x.latch, *x.observed):
            require(
                isinstance(identity, Edge)
                and all(
                    number(v) and v > 0
                    for v in (
                        identity.challenge,
                        identity.frame,
                        identity.attempt,
                        identity.link,
                        identity.bank,
                        identity.epoch,
                        identity.sequence,
                    )
                )
                and identity.direction == "tx",
                "edge identity",
            )
        require(e == x.latch and x.observed == (e,), "missing or ambiguous binding")
        require(
            e.challenge not in seen
            and e.epoch >= epoch
            and (e.epoch > epoch or e.sequence > sequence),
            "reused challenge or generation",
        )
        require(
            x.source == "independent_recorder" and x.plane == "calibrated_tx_pickup",
            "unusable source or plane",
        )
        require(
            number(x.word)
            and all(
                type(t) is int and t >= 0
                for t in (
                    x.issued,
                    x.lower,
                    x.upper,
                    x.receipt,
                    x.reference,
                    x.reference_ready,
                    x.valid_from,
                    x.expiry,
                    x.mapping_ready,
                    x.use,
                    x.path_min,
                    x.path_max,
                    x.calibration,
                    x.bias,
                )
            ),
            "malformed timing evidence",
        )
        # This generated stream assumes no wrap and distinct words. A reset,
        # link change or bank selection needs a separate hardware generation.
        require(
            e.epoch > epoch or (domain == (e.link, e.bank) and x.word > last_word),
            "source discontinuity or stale word",
        )
        require(
            last_issue
            < x.issued
            <= x.lower
            <= x.upper
            <= x.receipt
            <= x.use
            < x.issued + 3 * PS,
            "host chronology or freshness",
        )
        require(
            x.path_min <= x.path_max and x.mapping_ready <= x.use < x.expiry,
            "path or mapping unavailable",
        )
        error = x.calibration + x.bias
        a, b = x.reference - error, x.reference + error
        require(
            x.valid_from <= a and b <= x.reference_ready <= x.use and b < x.expiry,
            "reference timing",
        )
        # The recorder sees the pickup AFTER the station TX. Invert its delay.
        lo, hi = max(x.lower, a - x.path_max), min(x.upper, b - x.path_min)
        require(
            x.valid_from <= lo <= hi < x.expiry, "event outside calibration or host"
        )
        out.append((lo, hi))
        epoch, sequence, last_issue = e.epoch, e.sequence, x.issued
        last_word, domain = x.word, (e.link, e.bank)
        seen.add(e.challenge)
    return out


def example() -> Proof:
    edge = Edge(1, 2, 1, 3, 4, 5, 6)
    return Proof(
        edge,
        edge,
        (edge,),
        100,
        0,
        100 * US,
        300 * US,
        500 * US,
        220 * US,
        400 * US,
        0,
        1000 * US,
        350 * US,
        550 * US,
        10 * US,
        30 * US,
        3 * US,
        4 * US,
    )


def _intake() -> dict:
    x = example()
    e = x.expected
    stale = replace(e, challenge=2, frame=3, sequence=e.sequence + 1)
    reused = replace(stale, sequence=e.sequence)
    bad = {
        "old_word_new_echo": [replace(x, expected=stale, observed=(stale,))],
        "relabelled_word": [
            x,
            replace(x, issued=1, expected=stale, latch=stale, observed=(stale,)),
        ],
        "frame": [replace(x, latch=replace(e, frame=3))],
        "generation": [replace(x, observed=(replace(e, epoch=4),))],
        "bank": [replace(x, latch=replace(e, bank=1))],
        "retry": [replace(x, observed=(e, replace(e, attempt=2)))],
        "duplicate": [x, x],
        "reused_sequence": [
            x,
            replace(
                x,
                issued=1,
                expected=reused,
                latch=reused,
                observed=(reused,),
                word=x.word + 1,
            ),
        ],
        "plane": [replace(x, plane="send_return")],
        "source": [replace(x, source="projected_tsf")],
        "late_mapping": [replace(x, mapping_ready=x.use + 1)],
        "expiry": [replace(x, expiry=x.use)],
        "early": [replace(x, reference=50 * US)],
        "pending": [replace(x, reference_ready=x.use + 1)],
        "stale": [replace(x, use=3 * PS, expiry=4 * PS)],
    }
    rejected = {}
    for name, ledger in bad.items():
        try:
            admit(ledger)
        except ValueError as exc:
            rejected[name] = str(exc)
        else:
            raise ArithmeticError("accepted negative control")
    [(lo, hi)] = admit([x])
    if (lo, hi) != (183 * US, 217 * US):
        raise ArithmeticError("signed path or bias")
    # Same readings for repeated events with opposite constant recorder biases.
    # Even perfect path, rate and relative intervals cannot identify that bias.
    series = [
        replace(
            x,
            issued=x.issued + i * PS,
            lower=x.lower + i * PS,
            upper=x.upper + i * PS,
            receipt=x.receipt + i * PS,
            reference=x.reference + i * PS,
            reference_ready=x.reference_ready + i * PS,
            use=x.use + i * PS,
            expiry=4 * PS,
            word=x.word + i * US,
            expected=t,
            latch=t,
            observed=(t,),
            path_min=20 * US,
            path_max=20 * US,
            calibration=0,
        )
        for i in range(3)
        for t in (replace(e, challenge=i + 1, frame=i + 2, sequence=i + 6),)
    ]
    if admit(series) != [(196 * US + i * PS, 204 * US + i * PS) for i in range(3)]:
        raise ArithmeticError("common bias")
    return dict(
        bracket_ps=[lo, hi],
        rejected=rejected,
        common_bias_gap_ps=8 * US,
        qualified=False,
    )


def _ceil_tick(ps: int) -> int:
    return -(-ps // TICK)


def _stop(placement: int, jump: int, low: int, high: int, guard: bool) -> int:
    """First failing center age in integer ps. The center may be off the tick grid."""
    p = placement * US
    band = evidence.Band(0, 2 * p, low, high, jump)
    target = (200 - int(guard)) * US
    left, right = p, PS
    while right - left > 1:
        mid = (left + right) // 2
        if band.width(p + mid) < target:
            left = mid
        else:
            right = mid
    if not band.width(p + left) < target <= band.width(p + right):
        raise ArithmeticError("strict crossing")
    return right


def _scores(
    events: Sequence[tuple[int, int, int]],
    start: int,
    end: int,
    *,
    periodic: bool = False,
) -> list[dict]:
    result = []
    for p, j, (name, lo, hi) in product((0, 25), (0, 25), RATES):
        m, g = (_stop(p, j, lo, hi, guard) for guard in (False, True))
        for delay in (0, 23):
            lead = max(p * US, delay * PS // 1000)
            # In steady state score receipt to receipt, including the previous
            # event's tail until replacement. The archive instead has startup.
            shift = _ceil_tick(lead) if periodic else 0
            last = start + shift
            midpoint = guarded = gap = 0
            for c, q, stop in events:
                stop += shift
                ready = max(q, _ceil_tick(c + lead))
                midpoint += max(0, min(stop, _ceil_tick(c + m)) - ready)
                cut = min(stop, _ceil_tick(c + g))
                if ready < cut:
                    guarded += cut - ready
                    gap = max(gap, ready - last)
                    last = cut
            result.append(
                dict(
                    placement_us=p,
                    jump_us=j,
                    rate=name,
                    delay_ms=delay,
                    midpoint_stop_ps=m,
                    guarded_stop_ps=g,
                    midpoint=midpoint,
                    guarded=guarded,
                    gap=max(gap, end + shift - last),
                    ticks=end - start,
                )
            )
    return result


def _k_limits(delay_ms: int) -> dict:
    # 99.5% requires this last tick, not the first tick beyond it.
    last = PERIOD * 199 // 200 - 1 + max(delay_ms * HZ // 1000, 25 * US // TICK)
    t, p = F(last, HZ), F(25, US)
    limit = 98 / (t * t + p * p)
    require(limit * (t + p) < 200, "K threshold crosses saturation")
    return dict(
        delay_ms=delay_ms, last_required_age_ticks=last, exclusive_k_ppm_s=str(limit)
    )


def controls() -> dict:
    periodic: list[dict] = []
    for missed in (0, 1):
        n = PERIOD * (1 + missed)
        periodic.extend(
            dict(row, missed=missed)
            for row in _scores([(0, 0, n)], 0, n, periodic=True)
        )
    return dict(
        intake=_intake(), periodic=periodic, k_limits=[_k_limits(d) for d in (0, 23)]
    )


def _lower(x: Window, y: Window) -> F:
    """Necessary K if both event rates are nominal, allowing J=25 and both bins."""
    ds = y.p.soc - x.p.soc
    tsf = (y.p.tsf - x.p.tsf) * US
    lo, hi = (ds - 1) * 1_000_037, (ds + 1) * 1_000_039
    if tsf - 26 * US <= hi and tsf + 26 * US >= lo:
        return F(0)
    # On a disjoint interval the only possible interior extremum is a maximum.
    return min(F(4 * PS * US * (abs(d - tsf) - 26 * US), d * d) for d in (lo, hi))


def session(rows: Sequence[Window], start: int, end: int) -> dict:
    """Hypothetical evidence on archived host windows. No physical calibration."""
    motion.check(rows)
    require(
        number(start)
        and number(end)
        and start <= rows[0].p.lo
        and rows[-1].stop <= end
        and all(w.stop <= w.p.lo + 3 * HZ for w in rows),
        "sampler or expiry",
    )
    events = []
    translations = []
    for _, group in groupby(rows, key=lambda w: w.epoch):
        block = list(group)
        times, width = evidence._history(block)
        require(width >= 50 * US, "cannot place full independent interval")
        translations.append(width)
        for w, t in zip(block, times, strict=True):
            c = t + width // 2
            require(
                w.p.lo * TICK <= c - 25 * US
                and c + 25 * US <= w.p.hi * TICK
                and c + 25 * US < w.q * TICK,
                "unattainable event bracket",
            )
            events.append((c, w.q, w.stop))
    lower, ordinal = max(
        (
            (_lower(x, y), -i)
            for i, (x, y) in enumerate(pairwise(rows), 2)
            if x.epoch == y.epoch
        ),
        default=(F(0), 0),
    )
    require(lower <= 800, "inconsistent history")
    return dict(
        ticks=end - start,
        accepted=len(rows),
        epochs=len(translations),
        exposed=sum(w.stop - w.q for w in rows),
        minimum_translation_ps=min(translations),
        k_lower_ppm_s=str(lower),
        k_pair=-ordinal if lower else 0,
        coverage=_scores(events, start, end),
        qualified=False,
    )
