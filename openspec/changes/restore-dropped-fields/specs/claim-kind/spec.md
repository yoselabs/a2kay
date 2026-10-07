## ADDED Requirements

### Requirement: A claim says how sure we are

The kernel `claim` kind SHALL declare `confidence`, enum `low | medium | high`, optional: how sure we
are today, a judgement written beside the evidence.

#### Scenario: Low-confidence claims are one query
- **GIVEN** claims with `confidence` `low` and `high`
- **WHEN** `find(type="claim", where={"confidence": "low"})` is called
- **THEN** only the low-confidence claims are returned

#### Scenario: Another spelling is refused
- **WHEN** a claim is written with `confidence: M`
- **THEN** the write is refused with the valid values
