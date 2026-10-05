## MODIFIED Requirements

### Requirement: The keyword index keeps digits and rebuilds itself on a tokenizer change

The keyword (BM25) index SHALL keep digits in its tokens, so `R189`, `C22` and `2026` are terms, while keeping English stemming for prose and dropping English stopwords from a query. The index SHALL read `ё` as `е` (and `Ё` as `Е`) on both the index side and the query side, so either spelling finds the other. A query's terms SHALL be cut, case-folded and stripped of diacritics exactly as the index cuts its text. The index's built marker SHALL name the tokenizer configuration, the fold included; an index built under another configuration SHALL be cold, and the cold path SHALL rebuild it. No read SHALL rebuild the keyword index.

#### Scenario: An index from before the change is rebuilt on first read

- **GIVEN** a search index whose built marker names a different tokenizer
- **WHEN** `search(query="R189")` runs
- **THEN** the index is cold and is rebuilt by the cold path, and research `326`, which mentions `R189`, is returned

#### Scenario: Ids and dates are whole terms

- **GIVEN** an entity whose body says `Ticket R189 filed 2026-09-14`
- **WHEN** `find(text="R189")` or `find(text="2026-09-14")` is called
- **THEN** that entity is a `text` row

#### Scenario: Either spelling of ё finds the other

- **GIVEN** one note that says `ёлка` and another that says `елка`
- **WHEN** the text `ёлка`, `елка` or `ЁЛКА` is searched
- **THEN** both notes match
- **AND** a quoted phrase holding either spelling matches the note that holds that phrase

#### Scenario: A Russian word with й finds itself

- **GIVEN** a note that says `мой ёж`
- **WHEN** the text `мой` is searched
- **THEN** that note matches

## ADDED Requirements

### Requirement: Whole-word matching holds in every script

An exact term SHALL match whole, as `grep -w` would, where a word character is a letter or digit of any script and `_` separates. The snippet SHALL open at a match that is a whole word (an exact term) or at a word start (a word).

#### Scenario: A Cyrillic exact term never matches inside a longer word

- **GIVEN** a note whose body mentions `Москвач` early and `Москва-сити` later
- **WHEN** the text `"Москва"` is searched
- **THEN** that note matches, a note that only mentions `Москвач` does not, and the snippet shows `Москва-сити`, not `Москвач`
