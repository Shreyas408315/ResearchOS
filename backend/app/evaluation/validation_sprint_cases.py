"""Questions authored against the unchanged, synthetic Stage 1 corpus."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Case:
    id: str
    scope: str
    question: str
    group: str
    category: str
    source_question: str | None = None


NO_EVIDENCE = (
    Case("ne-alder-serial", "alder", "What is the individual factory serial number stamped on the RT-28 gauge used at Alder Brook in April?", "unanswerable", "unsupported_identifier"),
    Case("ne-alder-funding", "alder", "Which company paid for the six April Alder Brook monitoring stations?", "unanswerable", "unavailable_source"),
    Case("ne-alder-calibration-date", "alder", "On which calendar day was the Alder Brook conductivity probe last calibrated before April sampling?", "unanswerable", "unsupported_date"),
    Case("ne-alder-nitrate", "alder", "How many kilograms per day of nitrate left the restored Alder Brook reach in April?", "unanswerable", "nonexistent_value"),
    Case("ne-alder-discount", "alder", "What purchase discount did Alder Brook receive on the seventh monitoring station in the April restoration survey?", "unanswerable", "false_premise"),
    Case("ne-juniper-price", "juniper", "What electricity tariff in cents per kilowatt-hour was charged for the Juniper Hall February heating trial?", "unanswerable", "nonexistent_value"),
    Case("ne-juniper-lead", "juniper", "Who led the administration office's March tracer-decay audit?", "unanswerable", "unsupported_name"),
    Case("ne-juniper-shared-meter", "juniper", "After the office and Juniper Hall were combined onto one meter in February, what annual electricity draw did that meter record?", "unanswerable", "false_premise"),
    Case("ne-juniper-compressor", "juniper", "What is the manufacturer's serial number of the compressor used in the Juniper Hall heat pump?", "unanswerable", "unsupported_identifier"),
    Case("ne-juniper-night", "juniper", "What heating setpoint did Juniper Hall use overnight during the February trial?", "unanswerable", "similar_but_irrelevant"),
    Case("ne-linden-fare", "linden", "What exact single-ride fare did passengers pay on weekday Route L trips during the May Linden Loop study?", "unanswerable", "nonexistent_value"),
    Case("ne-linden-signer", "linden", "Which transit employee signed the May weekday Route L schedule?", "unanswerable", "unsupported_name"),
    Case("ne-linden-diesel", "linden", "What mass of diesel emissions in grams per bus-mile was measured during the Linden Loop weekend pilot?", "unanswerable", "unavailable_source"),
    Case("ne-linden-start", "linden", "What calendar date in May did the weekday Linden Loop study begin?", "unanswerable", "unsupported_date"),
    Case("ne-linden-rail-stop", "linden", "How long did the separate Linden rail shuttle dwell at Linden Library after it added that stop?", "unanswerable", "false_premise"),
    Case("ne-mica-batch", "mica", "What manufacturer's batch code identifies the kraft fibre used for Mica's virgin reference sheets?", "unanswerable", "unsupported_identifier"),
    Case("ne-mica-wavelength", "mica", "At what ultraviolet wavelength was the Mica recycled-fibre sheet brightness measured?", "unanswerable", "unsupported_detail"),
    Case("ne-mica-calibrator", "mica", "Who calibrated the 92 percent brightness reference tile in the Mica optical test?", "unanswerable", "unsupported_name"),
    Case("ne-mica-transverse", "mica", "What transverse tensile strength did Mica report for its recycled-paper sheets?", "unanswerable", "similar_but_irrelevant"),
    Case("ne-mica-audit-date", "mica", "On which date did an external auditor approve the first Mica recycled-sheet tensile test?", "unanswerable", "unavailable_source"),
)
PANEL_IDS = (
    "alder-direct", "mica-direct", "juniper-paraphrase", "linden-paraphrase", "alder-terminology",
    "mica-terminology", "alder-multi-page", "linden-multi-page", "juniper-multi-document", "mica-multi-document",
    "alder-partial", "linden-partial", "alder-ambiguous", "mica-ambiguous",
)


def live_cases(benchmark):
    original = {item.id: item for item in benchmark.questions}
    panel = tuple(Case(key, original[key].scope, original[key].question, original[key].answerability.value,
                       original[key].category.value, key) for key in PANEL_IDS)
    # Round-robin scopes and interleave the diagnostic panel before a possible
    # provider quota interruption. Evidence and questions are fixed before running.
    misses = tuple(NO_EVIDENCE[5 * scope + ordinal] for ordinal in range(5) for scope in range(4))
    return tuple(case for i, missed in enumerate(misses) for case in ((missed, panel[i]) if i < len(panel) else (missed,)))
