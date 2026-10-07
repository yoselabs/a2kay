## ADDED Requirements

### Requirement: A line too long for one part is read in parts of its characters

When an outline would list a line part holding a single line longer than one part's budget, the
outline SHALL instead list that line cut at word breaks into parts `lines:N:A-B` — characters `A`
(0-based) to `B` (excluded) of body line `N` — each within one part's budget, together covering the
line. `read(ref, section="lines:N:A-B")` SHALL return those characters whole. An id outside the line
SHALL fail as an unknown section.

#### Scenario: A raw transcript line is read to its end

- **GIVEN** a body whose `## Transcript` section is one line of 60,000 characters with a fact near its end
- **WHEN** an agent reads the section and then each id its outlines list
- **THEN** every part comes back whole within its budget and one of them holds the fact
