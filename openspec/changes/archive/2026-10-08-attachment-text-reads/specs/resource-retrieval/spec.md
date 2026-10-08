## ADDED Requirements

### Requirement: A text attachment reads by lines

`attachment(ref, name?, format="text", lines?)` SHALL return a text attachment (`text/*`,
`application/json`, `application/x-ndjson`) decoded as UTF-8: the lines `lines` names (`"A-B"`, or
`"A"` for line A on; line 1 when absent), cut to at most 64 KiB of whole lines, always at least
one. The result SHALL carry `text`, `lines` (the range returned, `"A-B"`) and `line_count` (the
file's lines), so a caller continues from the line after the range. It SHALL work at any size up
to the attachment store cap, since only the window crosses the wire. An attachment of another
media type, or one that does not decode as UTF-8, SHALL fail `invalid_argument` naming
`format="bytes"`. A `lines` that is not a range of positive integers, or that starts past the
last line, SHALL fail `invalid_argument`.

#### Scenario: A 2 MB CSV reads in windows

- **GIVEN** an attachment `data.csv` of 2 MB, 40,000 lines
- **WHEN** `attachment(ref=…, name="data.csv", format="text")` is called
- **THEN** it returns lines 1 to N as text, under 64 KiB, with `lines == "1-N"` and `line_count == 40000`
- **AND** `attachment(…, format="text", lines="N+1-40000")` returns the next window

#### Scenario: A binary attachment is not text

- **WHEN** `attachment(ref=…, name="mic.wav", format="text")` is called
- **THEN** it fails `invalid_argument`, naming `format="bytes"`
