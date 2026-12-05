"""Conservative acceptance for the opt-in selective extractor."""

import re

from .evidence import normalize

UNCERTAIN = re.compile(
    r"\b(?:might|may|could|unconfirmed|hypothetical|draft only|not yet approved|"
    r"pending approval|proposal only|not confirmed|under consideration|"
    r"if (?:approved|funded|accepted))\b", re.I,
)


def uncertain_context(source, quote):
    span = normalize(quote)
    sentences = [normalize(item) for item in re.split(r"(?<=[.!?])\s+|\n+", source)]
    contexts = [sentence for sentence in sentences if span in sentence]
    return bool(UNCERTAIN.search(span) or (contexts and all(UNCERTAIN.search(s) for s in contexts)))


def verified_output(result, source):
    """Use the original schema and registry, rejecting unverifiable output as a unit."""
    from .generation import canonical_premise, supports_number

    canonical_source = normalize(source)
    def verified(value):
        if isinstance(value, dict):
            quote = value.get("evidence_span")
            if quote is not None:
                span = normalize(quote)
                if not span or span not in canonical_source:
                    return False
                if uncertain_context(source, span):
                    return False
            return all(verified(item) for item in value.values())
        if isinstance(value, list):
            return all(verified(item) for item in value)
        return True

    if result.event_date or result.date_evidence:
        if (not result.event_date or not result.date_evidence or
                result.event_date.isoformat() not in result.date_evidence or
                normalize(result.date_evidence) not in canonical_source):
            return False
    return (
        verified(result.model_dump(exclude_none=True))
        and all(canonical_premise(item) and supports_number(item) for item in result.premises)
    )
