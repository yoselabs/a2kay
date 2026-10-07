## ADDED Requirements

### Requirement: A passage inside a long line opens its own window

A `find` passage whose chunk lies inside one body line longer than one read part SHALL name as its
`section` the chunk's own characters, `lines:N:A-B`, so `read(ref, section)` opens the text around
the hit.

#### Scenario: A hit deep in a transcript line is one read away

- **GIVEN** a call whose transcript is one 60,000-character line holding "больше 20 штук" past its middle
- **WHEN** `find` returns a passage on that phrase
- **THEN** its `section` is `lines:N:A-B` and `read(ref, section)` returns text holding the phrase
