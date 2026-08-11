"""Replace internal case identifiers with pseudonyms before publishing.

``opendatahub-io/strat-creator`` is public; the eval cases are real internal
RFEs. A case identifier is not just a ticket key — ``build_dataset.py`` builds
it as ``f"{rfe_key}-{slugify(title)}"``, so publishing one leaks the RFE title
along with the key, and the set of them leaks the composition of the dataset.

The summary prompt already forbids reproducing case content, but a prompt is a
guardrail, not a boundary: it is generated inside the sandbox by a model
running PR-controlled skills. This module is the boundary. It runs host-side,
after the summary comes back and before anything is posted, and it is the only
thing standing between an internal key and a public comment.

Pseudonyms are assigned from the *dataset*, not from the summary text, so a run
that scores a subset still labels each case the way a full run would and two
runs stay comparable. Anything key-shaped that survives the mapping is replaced
outright — an unrecognized key is a leak, not an edge case.
"""

from __future__ import annotations

import re
from pathlib import Path

# RHAIRFE-1595, RHAISTRAT-400, and the case-dir form that appends a title slug
# (RHAIRFE-1595-enable-widget-federation). The slug run stops at whitespace, so
# a key in prose does not swallow the words after it.
CASE_ID_RE = re.compile(r"\bRHAI(?:RFE|STRAT)-\d+(?:-[A-Za-z0-9]+)*\b")

# Just the key, for mapping a bare RHAIRFE-1595 back to the case it belongs to.
_KEY_RE = re.compile(r"^RHAI(?:RFE|STRAT)-\d+")

REDACTED = "`[redacted]`"


def build_case_map(dataset_dir: str | Path) -> dict[str, str]:
    """Map every case identifier under *dataset_dir* to ``case-NN``.

    Both the full identifier and its bare ticket key map to the same pseudonym,
    so it does not matter which form the summary used. Ordering is the sorted
    case list — stable for a given dataset, and meaningless to a reader who
    does not already have it.
    """
    root = Path(dataset_dir)
    if not root.is_dir():
        return {}

    cases = sorted(p.name for p in root.iterdir() if p.is_dir())
    width = max(2, len(str(len(cases))))

    mapping: dict[str, str] = {}
    for index, case_id in enumerate(cases, start=1):
        pseudonym = f"case-{index:0{width}d}"
        mapping[case_id] = pseudonym
        key_match = _KEY_RE.match(case_id)
        if key_match:
            mapping.setdefault(key_match.group(0), pseudonym)
    return mapping


def anonymize(text: str, case_map: dict[str, str]) -> tuple[str, int]:
    """Pseudonymize *text*, returning the result and the count of unmapped hits.

    A non-zero count means something key-shaped was not in the dataset — a
    hallucinated identifier, or a case built outside the mapped tree. Those are
    redacted rather than passed through, and reported so the discrepancy is
    visible in the job log instead of only in the published comment.
    """
    unmapped = 0

    def substitute(match: re.Match[str]) -> str:
        nonlocal unmapped
        found = match.group(0)
        if found in case_map:
            return case_map[found]
        key_match = _KEY_RE.match(found)
        if key_match and key_match.group(0) in case_map:
            return case_map[key_match.group(0)]
        unmapped += 1
        return REDACTED

    return CASE_ID_RE.sub(substitute, text), unmapped


def render_case_map(case_map: dict[str, str]) -> str:
    """Render the pseudonym mapping for the internal job artifacts.

    This is the other half of the scheme: the public comment is readable only
    because this file exists somewhere private to map it back.
    """
    lines = [
        "# Case pseudonym mapping",
        "",
        "Internal. The public PR comment uses the pseudonyms in the left column.",
        "",
        "| Pseudonym | Case |",
        "|---|---|",
    ]
    # Only the full identifiers — the bare-key aliases would just duplicate rows.
    full = {case: alias for case, alias in case_map.items() if not _KEY_RE.fullmatch(case)}
    for case_id, pseudonym in sorted(full.items(), key=lambda item: item[1]):
        lines.append(f"| {pseudonym} | {case_id} |")
    return "\n".join(lines) + "\n"
