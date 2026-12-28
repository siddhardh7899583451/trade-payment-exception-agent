"""Pure metric calculation functions for engine evaluation."""

from collections import defaultdict

from exc_assistant.models.audit import PerCodeStats
from exc_assistant.models.enums import OPERATIONAL_EXCEPTION_CODES
from exc_assistant.models.exception import MatchResult
from exc_assistant.models.labels import CaseLabel


def compute_per_code_stats(
    results_by_id: dict[str, MatchResult], labels: list[CaseLabel]
) -> tuple[PerCodeStats, ...]:
    tp: dict[str, int] = defaultdict(int)
    fp: dict[str, int] = defaultdict(int)
    fn: dict[str, int] = defaultdict(int)
    support: dict[str, int] = defaultdict(int)

    for lbl in labels:
        expected = {c.value for c in lbl.expected_exception_codes}
        predicted = {c.value for c in results_by_id[lbl.case_id].exception_codes}
        for code in expected:
            support[code] += 1
        for code in expected | predicted:
            if code in expected and code in predicted:
                tp[code] += 1
            elif code in predicted:
                fp[code] += 1
            else:
                fn[code] += 1

    stats: list[PerCodeStats] = []
    for code_enum in OPERATIONAL_EXCEPTION_CODES:
        code = code_enum.value
        t, f_pos, f_neg = tp[code], fp[code], fn[code]
        prec = t / (t + f_pos) if (t + f_pos) else 0.0
        rec = t / (t + f_neg) if (t + f_neg) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        stats.append(
            PerCodeStats(
                code=code,
                support=support[code],
                tp=t,
                fp=f_pos,
                fn=f_neg,
                precision=round(prec, 4),
                recall=round(rec, 4),
                f1=round(f1, 4),
            )
        )
    return tuple(stats)
