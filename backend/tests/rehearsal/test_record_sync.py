from __future__ import annotations

import base64
from asyncio import run
from datetime import UTC, datetime, timedelta, tzinfo
from types import SimpleNamespace

import pytest
from git_porcelain.testing import git

from a2kay.core.files import frontmatter_io
from a2kay.services.files import store as file_store
from a2kay.vaultfiles.identity import identify
from tests.rehearsal.rig import MergeRuleUnmetError, Rig, documents, execute, head, person_update

pytestmark = [pytest.mark.slow, pytest.mark.git]
record_merge_missing = pytest.mark.xfail(
    strict=True,
    raises=MergeRuleUnmetError,
    reason="record merge wiring missing: file merge conflicts and locks the vault instead of resolving records",
)


def require(condition: bool, observed: object) -> None:
    if not condition:
        raise MergeRuleUnmetError(str(observed))


def test_different_records_control(rig: Rig) -> None:
    before = head(rig.left), head(rig.right)
    for c, name in ((rig.left, "harbor-note"), (rig.right, "island-note")):
        _ = run(c.entity_router.create(type_="note", id_=name, title=name))
    assert (head(rig.left), head(rig.right)) != before
    rig.diverged()
    rig.converge()
    for c in (rig.left, rig.right):
        assert {d.frontmatter["title"] for d in documents(c, "note")} == {"harbor-note", "island-note"}
        for ref in ("note/harbor-note", "note/island-note"):
            assert run(c.entity_router.read(ref=ref)).meta.version
        assert documents(c, "ask") == []


@record_merge_missing
def test_different_fields_of_one_record_are_both_kept(rig: Rig) -> None:
    person_update(rig.left, {"country": "Harborland"}, "harbor-person")
    person_update(rig.right, {"website": "https://island.invalid"}, "island-person")
    rig.diverged()
    rig.converge()
    for c in (rig.left, rig.right):
        fields = rig.fields(c)
        require(fields["country"] == "Harborland" and fields["website"] == "https://island.invalid", fields)
        require(not documents(c, "ask"), "independent field edits unexpectedly asked")


@pytest.mark.parametrize(
    "stamp_delta",
    [
        0,
        pytest.param(
            60,
            marks=pytest.mark.xfail(
                strict=True,
                raises=MergeRuleUnmetError,
                reason="record merge wiring missing: identical field edits with different updated stamps lock in file merge",
            ),
        ),
    ],
)
def test_identical_edits_are_accepted_without_asking(rig: Rig, monkeypatch: pytest.MonkeyPatch, stamp_delta: int) -> None:
    stamp = datetime(2027, 1, 1, tzinfo=UTC)
    for i, (c, person) in enumerate(((rig.left, "harbor-person"), (rig.right, "island-person"))):
        now = stamp + timedelta(seconds=stamp_delta * i)

        def frozen_now(_tz: tzinfo | None, *, at: datetime = now) -> datetime:
            return at

        monkeypatch.setattr(file_store, "datetime", SimpleNamespace(now=frozen_now))
        person_update(c, {"country": "Harborland"}, person)
    rig.diverged()
    rig.converge()
    for c in (rig.left, rig.right):
        assert rig.fields(c)["country"] == "Harborland"
        assert documents(c, "ask") == []


@record_merge_missing
def test_people_clashing_on_one_field_keep_the_other_value_in_an_ask(rig: Rig) -> None:
    values = {"Harborland", "Islandland"}
    person_update(rig.left, {"country": "Harborland"}, "harbor-person")
    person_update(rig.right, {"country": "Islandland"}, "island-person")
    rig.diverged()
    rig.converge()
    for c in (rig.left, rig.right):
        winner = rig.fields(c)["country"]
        require(winner in values, winner)
        loser = next(value for value in values if value != winner)
        asks = documents(c, "ask")
        preserved = []
        for ask in asks:
            payload = ask.frontmatter.get("payload", {})
            assert isinstance(payload, dict)
            content = payload.get("content")
            if isinstance(content, str):
                preserved.append(base64.urlsafe_b64decode(content).decode())
            preserved.append(str(payload))
        require(any(loser in content for content in preserved), {"winner": winner, "asks": asks})


@record_merge_missing
@pytest.mark.parametrize("case", ["same-job", "different-jobs-different-fields", "different-jobs-same-field"])
def test_completed_offline_job_runs_reconcile_on_reconnect(rig: Rig, case: str) -> None:
    rig.offline(rig.right)
    name = "rehearsal-job"
    late_name = name if case == "same-job" else "another-job"
    published: dict[str, object] = {"country": "Remote result"}
    late: dict[str, object] = (
        {"website": "https://late.invalid"} if case == "different-jobs-different-fields" else {"country": "Late result"}
    )
    if case == "same-job":
        late["website"] = "https://late.invalid"
    _ = run(execute(rig.left, name, published))
    _ = run(execute(rig.right, late_name, late, created="late-followup" if case == "same-job" else None))
    rig.diverged()
    assert rig.sync(rig.left).state == "ok"
    published_head = head(rig.left)
    assert git(rig.remote, "rev-parse", "main").strip() == published_head
    assert rig.sync(rig.right).state == "offline"
    assert head(rig.right) != published_head
    if case == "same-job":
        assert len(documents(rig.right, "note")) == 1
    rig.reconnect(rig.right)
    rig.converge()
    for c in (rig.left, rig.right):
        fields = rig.fields(c)
        require(fields["country"] == "Remote result", fields)
        if case == "different-jobs-different-fields":
            require(fields["website"] == "https://late.invalid", fields)
        if case == "same-job":
            require(fields["website"] == "https://acme.invalid", fields)
            require(not documents(c, "note"), "late job's newly created follow-up survived")
            require(not (c.layout.vault_root / "Notes/late-followup.md").exists(), "late follow-up remains on disk")
    if case == "same-job":
        for c in (rig.left, rig.right):
            titles = [d.frontmatter.get("title") for d in documents(c, "ask")]
            require(not titles, f"values are right on both servers, but the dropped second run still asks the owner: {titles}")


@pytest.mark.xfail(
    strict=True,
    raises=MergeRuleUnmetError,
    reason="record merge wiring missing: Git merges different paths with duplicate org/2 ids; no renumber or link rewrite",
)
def test_colliding_numbers_renumber_the_unpublished_record_and_its_links(rig: Rig) -> None:
    created = []
    for c, title, link in ((rig.left, "Fabrikam", "published-link"), (rig.right, "Zephyr", "late-link")):
        before = head(c)
        result = run(c.entity_router.create(type_="org", title=title))
        created.append(result.ref)
        _ = run(c.entity_router.create(type_="note", id_=link, title=link, body=f"See [[{result.ref}|{title}]].\n"))
        assert head(c) != before
    assert created[0] == created[1] == "org/2", "the two allocators must actually collide"
    rig.diverged()
    rig.converge()
    for c in (rig.left, rig.right):
        orgs = documents(c, "org")
        require({d.frontmatter["title"] for d in orgs} == {"Acme", "Fabrikam", "Zephyr"}, orgs)
        ids = [
            identity.id
            for path in c.layout.vault_root.rglob("README.md")
            if (identity := identify(str(path.relative_to(c.layout.vault_root)), frontmatter_io.read(path).frontmatter, c.ontology.schemas))
            is not None
            if identity.type == "org"
        ]
        require(len(set(ids)) == len(ids), {"duplicate ids after successful sync": ids})
        remote = run(c.entity_router.read(ref="org/2"))
        require(remote.title == "Fabrikam", remote)
        for link, title in (("published-link", "Fabrikam"), ("late-link", "Zephyr")):
            note = run(c.entity_router.read(ref=f"note/{link}"))
            expected = "org/2" if link == "published-link" else "org/3"
            require(expected in note.body, note.body)
            target = run(c.entity_router.read(ref=expected))
            require(target.title == title, target)
        require(not documents(c, "ask"), "number collision unexpectedly asked")
