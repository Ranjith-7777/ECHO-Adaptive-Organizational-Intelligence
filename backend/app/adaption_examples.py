"""Retrieve approved synthetic extraction examples without a network dependency."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re


DATA = Path(__file__).with_name("data")
EXAMPLES = DATA / "adaption_examples.json"
REPORT = DATA / "adaption_report.json"
STOP = frozenset("a an and after as at before for from has in is it of on the to was with".split())
CONCEPTS = (
    r"\b(?:duplicat\w*|repeat\w*|replay\w*|retr(?:y|ies|ied)|idempoten\w*|dedup\w*)\b",
    r"\b(?:budget|spend\w*|fund\w*|expenditure|usd)\b",
    r"\b(?:prohibit\w*|permit\w*|allow\w*|managed services|blocked|rejected)\b",
    r"\b(?:depend\w*|downstream|upstream|require\w* the .*decision)\b",
    r"\b(?:limit|ceiling|capacity|requests|connections)\b",
    r"\b(?:ledger|persist\w*|shared|manifest|identifiers|store)\b",
    r"\b(?:mandatory|require\w*|certific\w*|inspection|must)\b",
    r"\b(?:could|might|may|unconfirmed|pending|possible|suspect\w*|discuss\w*)\b",
)
PATTERNS = tuple(re.compile(expression, re.IGNORECASE) for expression in CONCEPTS)


@dataclass(frozen=True)
class Example:
    row_id: str
    source: str
    target: dict
    mechanism: str


def read_artifact(path):
    try:
        content = path.read_bytes()
        value = json.loads(content)
        return value if isinstance(value, dict) else {}, sha256(content).hexdigest()
    except (OSError, ValueError):
        return {}, ""


@lru_cache(maxsize=4)
def load_examples(path=EXAMPLES):
    artifact, digest = read_artifact(path)
    try:
        if artifact.get("schema_version") != "echo-extraction-v3" or not artifact["run_id"]:
            return (), ""
        rows = tuple(Example(**row) for row in artifact["examples"])
        if not rows or len(rows) > 100 or any(
            not row.source or len(row.source) > 2000 or not isinstance(row.target, dict)
            for row in rows
        ):
            return (), ""
        return rows, digest
    except (KeyError, TypeError, ValueError):
        return (), ""


def signals(text):
    words = set(re.findall(r"[a-z][a-z0-9]+", text.casefold())) - STOP
    concepts = {index for index, pattern in enumerate(PATTERNS) if pattern.search(text)}
    return words, concepts


def select_examples(document, examples, limit=2, *, selective=False):
    words, concepts = signals(document)
    ranking = []
    for example in examples:
        if example.source.casefold().strip() == document.casefold().strip():
            continue
        source_words, source_concepts = signals(example.source)
        overlap = 3 * len(concepts & source_concepts) + len(words & source_words)
        if overlap >= 2:
            ranking.append((-overlap, example.row_id, example))
    ordered = [item[2] for item in sorted(ranking)]
    if not selective or not ordered:
        return ordered[:limit]
    top = ordered[0]
    focused = [item for item in ordered[1:] if item.mechanism == top.mechanism and bool(item.target) != bool(top.target)]
    contrasted = [item for item in ordered[1:] if bool(item.target) != bool(top.target)]
    return [top, *(focused or contrasted or ordered[1:])[:max(0, limit - 1)]]


def replay_report():
    report, _ = read_artifact(REPORT)
    return report or None
