---
id: 0033
title: Rent leaf converters; A2K owns projection orchestration
statement: Attachments are never converted in-process; a kind may declare a projection job that A2K schedules into the sandboxed job runtime, renting leaf converters (docling, pandoc, whisper and others).
concerns: [attachments]
status: accepted
decided_by: owner
updated: 2026-07-15
---

# 0033 — Rent leaf converters; A2K owns projection orchestration

## Decision

In the context of turning a raw attachment (a PDF deck, a call recording) into an entity's markdown body, facing the choice between the shipped v0.1 model (an `upload` verb that converts one file in-process, synchronously, universally) versus a projection model, we decided **an attachment is never converted in-process on the write path; instead a kind may declare an optional projection job that A2K schedules into the existing sandboxed job runtime to fill the body from the raw attachment**, with A2K **owning** the orchestration (which converter runs for which kind, when it runs, the pending→done queue, the status surface) and **renting** every leaf converter (docling, pandoc, markitdown, trafilatura, faster-whisper, RapidOCR — all offline-bakeable, permissive-licensed), accepting that projection is asynchronous and eventually-consistent rather than immediate, because parsing untrusted binary in the request path is an RCE surface, universal conversion is the minority case (most attachments are raw sidecars kept raw), a 155 MB call recording cannot be converted synchronously in a verb, and the converter ecosystem moves faster than A2K should — the durable asset is the *policy* (per-kind selection + queue + status), not the parsers.

**A2K owns (build):** the per-kind `projection` declaration; scheduling a projection into the Change-A sandbox (subprocess + trust + timeout + rlimits + STDIN args); the queue (the graph index used as the durable queue — `pending` = a query, running is in-memory, only `pending→done` persists); the projection-status read enricher (the second registration on the surface-hardening D seam); the machine-exclusive managed body region a projection fills idempotently.

**A2K rents (buy), all offline-baked, permissive:** the refreshed R142 converter matrix —

| Input | Engine | License |
|---|---|---|
| pdf | docling | MIT |
| docx | pandoc (`--track-changes=all`) | permissive (subprocess) |
| pptx | markitdown + python-pptx notes pass | permissive |
| xlsx | markitdown | permissive |
| html | trafilatura | Apache-2.0 |
| legacy .doc/.ppt/.xls | LibreOffice headless → re-dispatch | LGPL (subprocess) |
| **image** | **RapidOCR** | **Apache-2.0** *(new slot vs R142)* |
| **audio** | **faster-whisper + ffmpeg** | **MIT** *(new slot vs R142)* |

**Excluded on license/OSI grounds** (not footprint): Marker (GPL), MinerU (non-OSI), pymupdf4llm (AGPL — opt-in speed lane only). **Never route audio through markitdown** — it falls back to Google Web Speech, a silent network egress; the offline deployment (models baked, `HF_HUB_OFFLINE=1`, fail-loud) forbids it.

## Context

The dogfood eval (real vault `~/Documents/Knowledge`) showed binaries are overwhelmingly **raw 0..N sidecars** of an entity, unconverted: `Calls/` = 790 wavs, each call is one md transcript + two wav sidecars (`audio.mic`/`audio.system`, 65–155 MB, whisper-transcribed, NOT docling-converted); projects carry decks/diagrams raw. So the v0.1 "upload 1 file → convert in-process → stub entity" (ADR 0021/0022, KB-side) is (a) the minority case, (b) an in-process untrusted-parser RCE surface, and (c) impossible for large audio. Change B1 (`entity-attachments`) already made attachments first-class raw sidecars. This ADR replaces the conversion strategy: conversion becomes **projection** — internal, selective, per-kind, sandboxed.

## Rejected

- **Keep the in-process `upload` + universal `convert`** — untrusted-parser RCE on the write path; can't handle 155 MB audio synchronously; converts the minority case by default.
- **Build our own converters** — the ecosystem outpaces us; the leaf parsers are commodities; the moat is the per-kind policy + queue + status, not the parsing.
- **A separate SQLite/broker queue** — the graph index already durably records every node; `projection_status` is a column + a `WHERE`, so the index *is* the queue (crash → still `pending` → idempotent re-run). No second store.
- **Convert every attachment** — most are raw sidecars; projection is opt-in per kind (calls → transcribe, docs → docling, diagrams → none).

Governing principle (Robin): **ship flexible, observe, adjust** — because projection is internal, *when* it runs is a tunable policy, not a wire contract. Builds on [[0026-everything-is-a-node-registered-kinds]] (kinds declare behavior) and the surface-hardening read-enricher seam (status surface). Full converter analysis: [[Researches/142-markdown-conversion-engines]].

## History

- 2026-07-06: decided (owner). Rent leaf converters, own projection orchestration; replaces the v0.1 in-process `upload`/`convert` strategy.
- 2026-07-15: amends 0033 from [[0034-attachment-ingestion-mode-matched-widget-first]] (proposed): the inline-bytes public `create(file=)` argument is removed (base64 through the model's context); the projection orchestration here is unchanged, only the byte-ingress surface changes.
