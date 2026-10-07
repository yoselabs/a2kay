"""The content lift (content-homes): facts out of `extra` into their declared homes.

A fictional K tree in a real git repo (dates pinned per commit) beside a throwaway vault
holding what the July migration left: slug titles, codes and dates in `extra`.
"""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.cli import migrate
from a2kay.services.files.walk import iter_entities
from a2kay.services.migration import lift
from a2kay.services.migration.k_history import read_history
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.core.entity import Entity


def _git(cwd: Path, *args: str, when: str | None = None) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "S", "GIT_AUTHOR_EMAIL": "s@example.com"}
    env |= {"GIT_COMMITTER_NAME": "S", "GIT_COMMITTER_EMAIL": "s@example.com"}
    if when is not None:
        env |= {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)


def _put(root: Path, rel: str, text: str = "---\ntitle: x\n---\nbody\n") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _k_tree(tmp_path: Path) -> Path:
    k = tmp_path / "k"
    k.mkdir()
    _git(k, "init", "-q", "-b", "main")
    _put(k, "Researches/042-agent-harness/readme.md")
    _put(k, "Projects/052-acme-rollout/README.md")
    _put(k, "Projects/052-acme-pilot/README.md")
    _put(k, "Inbox/I0001-idea.md")
    _git(k, "add", "-A")
    _git(k, "commit", "-qm", "root", when="2026-03-01T09:00:00+00:00")
    _put(k, "Researches/043-zephyr/readme.md")
    _put(k, "Researches/044-old-name/readme.md")
    _git(k, "add", "-A")
    _git(k, "commit", "-qm", "two", when="2026-03-14T09:00:00+00:00")
    _git(k, "mv", "Researches/044-old-name", "Researches/044-new-name")
    _git(k, "commit", "-qm", "rename", when="2026-05-01T09:00:00+00:00")
    return k


def _vault(tmp_path: Path) -> Components:
    """A vault with no history yet: the fixture's writes are one commit, made after them."""
    vault = tmp_path / "vault"
    vault.mkdir()
    return init_and_build("lift", vault_root=vault, config_root=tmp_path / "config", pack="k")


def _create(c: Components, kind: str, id_: str | None, title: str, extra: dict[str, Any] | None = None, **kw: Any) -> str:
    fields = {**kw.pop("fields", {}), **({"extra": extra} if extra else {})}
    return run(c.entity_router.create(type_=kind, id_=id_, title=title, fields=fields, **kw)).ref


World = tuple["Components", "Path", dict[str, str]]


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> World:
    """One world for the tests that only read it."""
    return _build(tmp_path_factory.mktemp("world"))


@pytest.fixture
def fresh(tmp_path: Path) -> World:
    """A world of its own, for a test that writes."""
    return _build(tmp_path)


def _build(tmp_path: Path) -> World:
    k = _k_tree(tmp_path)
    c = _vault(tmp_path)
    refs = {
        "harness": _create(
            c,
            "research",
            "1",
            "agent harness",
            {
                "k_source": "Researches/042-agent-harness",
                "k_frontmatter": {"id": 42, "name": "R42: Agent harnesses", "aliases": ["harness"], "created": "2026-02-20"},
            },
            body="# R42: Agent harnesses\n\nSee [zephyr notes](../043-zephyr/readme.md) and [gone](../999-gone/readme.md).\n",
        ),
        "zephyr": _create(c, "research", "2", "Zephyr", {"k_source": "Researches/043-zephyr", "k_frontmatter": {"id": "R043"}}),
        "renamed": _create(
            c, "research", "3", "new name", {"k_source": "Researches/044-new-name", "k_frontmatter": {"created": "2026-06-01"}}
        ),
        "rollout": _create(c, "project", "3", "acme rollout", {"k_source": "Projects/052-acme-rollout", "k_frontmatter": {"id": 52}}),
        "pilot": _create(c, "project", "4", "Pilot, hand titled", {"k_source": "Projects/052-acme-pilot", "k_frontmatter": {"id": 52}}),
        "robin": _create(c, "person", None, "Robin Vale"),
        "fabrikam": _create(c, "company", None, "Fabrikam"),
        "contoso_a": _create(c, "company", None, "Contoso"),
    }
    refs["contoso_b"] = _create(c, "company", "99", "contoso ")
    refs["linker"] = _create(c, "company", None, "Zephyr Labs", body=f"Partner of [[{refs['contoso_a']}|Contoso]].\n")
    refs["call"] = _create(
        c,
        "call",
        "2026-03-15_10-00-00Z",
        "03 15_10 00 00Z",
        {
            "k_frontmatter": {
                "participants": [
                    {"email": "robin@example.com", "name": "Robin Vale", "present": True},
                    {"email": "s2@example.com", "name": "Speaker 2", "present": True},
                    {"email": "sam@example.com", "name": "Sam Okoro", "present": False},
                ],
                "people": [{"name": "R. Vale", "slug": "007-r-vale", "confidence": 0.2}],
                "companies": [{"name": "Fabrikam", "slug": "fabrikam", "confidence": 0.9}],
                "projects": [{"name": "Acme Rollout Programme", "slug": "052-acme-rollout", "confidence": 0.8}],
            }
        },
        fields={"recorded_at": "2026-03-15T10:00:00Z"},
        body="[00:00] hello\n",
    )
    refs["decision"] = _create(
        c,
        "decision",
        None,
        "Pick the small harness",
        {"k_frontmatter": {"decided": "2026-07-02", "id": "D3"}},
        parent=refs["harness"],
        body="Y.\n",
    )
    refs["journal"] = _create(c, "journal", "2026-05-07", "2026-05-07", body="## Plan\n\nx\n\n## Shipped the pilot\n\ny\n")
    refs["capture"] = _create(c, "capture", None, "idea", {"k_source": "Inbox/I0001-idea.md", "k_frontmatter": {"date": "2026-02-01"}})
    c.close()
    _git(c.layout.vault_root, "init", "-q", "-b", "main")
    _git(c.layout.vault_root, "add", "-A")
    _git(c.layout.vault_root, "commit", "-qm", "what July left")
    return c, k, refs


def _plan(world: World) -> lift.LiftPlan:
    c, k, _ = world
    return lift.plan(c.layout.vault_root, c.ontology.schemas, k, read_history(k))


def _change(plan: lift.LiftPlan, step: str, ref: str) -> lift.Change | None:
    return next((ch for ch in plan.steps[step].changes if ch.ref == ref), None)


# --- K history ----------------------------------------------------------------


def test_first_add_follows_renames_and_folders_take_their_earliest_file(tmp_path: Path) -> None:
    history = read_history(_k_tree(tmp_path))
    assert history is not None

    assert history.added("Researches/043-zephyr/readme.md") == datetime(2026, 3, 14, 9, tzinfo=UTC)
    assert history.added("Researches/044-new-name") == datetime(2026, 3, 14, 9, tzinfo=UTC)
    assert history.added("Researches/042-agent-harness") == datetime(2026, 3, 1, 9, tzinfo=UTC)
    assert history.root == datetime(2026, 3, 1, 9, tzinfo=UTC)
    assert history.added("Researches/nope") is None


def test_a_folder_that_is_no_repo_has_no_history(tmp_path: Path) -> None:
    assert read_history(tmp_path) is None


# --- (a) aliases --------------------------------------------------------------


def test_codes_folder_names_and_k_aliases_become_aliases(world: World) -> None:
    refs = world[2]
    plan = _plan(world)

    harness = _change(plan, "aliases", refs["harness"])
    assert harness is not None
    assert harness.set == {"aliases": ["R42", "R042", "harness", "042-agent-harness"]}
    zephyr = _change(plan, "aliases", refs["zephyr"])
    assert zephyr is not None
    assert zephyr.set["aliases"][:2] == ["R43", "R043"]


def test_a_typed_id_is_an_alias_bare_and_under_its_owner_code(world: World) -> None:
    refs = world[2]
    decision = _change(_plan(world), "aliases", refs["decision"])
    assert decision is not None
    assert decision.set == {"aliases": ["R42:D3", "D3"]}


def test_a_reused_code_is_a_collision_written_to_neither(world: World) -> None:
    refs = world[2]
    plan = _plan(world)

    for key in ("rollout", "pilot"):
        change = _change(plan, "aliases", refs[key])
        assert change is not None
        assert "P52" not in change.set["aliases"]
    assert any(f"{refs['rollout']}, {refs['pilot']}" in line for line in plan.steps["aliases"].review["collisions"])


# --- (b) dates ----------------------------------------------------------------


def test_created_is_the_earlier_of_the_k_add_commit_and_frontmatter(world: World) -> None:
    """A file is committed no earlier than it is written, so the add commit is an upper
    bound: K's root commit and later bulk imports are floors, an earlier hand date wins."""
    refs = world[2]
    plan = _plan(world)

    harness = _change(plan, "dates", refs["harness"])
    assert harness is not None
    assert harness.created == datetime(2026, 2, 20, tzinfo=UTC)
    assert plan.steps["dates"].counts["created_git_vs_frontmatter_over_a_day"] == 2
    assert plan.steps["dates"].counts["created_from_frontmatter"] >= 1
    renamed = _change(plan, "dates", refs["renamed"])
    assert renamed is not None
    assert renamed.created == datetime(2026, 3, 14, 9, tzinfo=UTC)


def test_empty_domain_dates_are_filled_from_extra_the_id_and_k(world: World) -> None:
    refs = world[2]
    plan = _plan(world)

    decision = _change(plan, "dates", refs["decision"])
    journal = _change(plan, "dates", refs["journal"])
    capture = _change(plan, "dates", refs["capture"])
    assert decision is not None
    assert decision.set == {"date": "2026-07-02"}
    assert journal is not None
    assert journal.set == {"date": "2026-05-07"}
    assert capture is not None
    assert capture.set == {"arrived_at": "2026-02-01"}


# --- (c) attendees ------------------------------------------------------------


def test_unique_names_become_links_and_the_rest_are_counted(world: World) -> None:
    refs = world[2]
    plan = _plan(world)

    call = _change(plan, "attendees", refs["call"])
    assert call is not None
    assert call.set == {
        "people": [f"[[{refs['robin']}|Robin Vale]]"],
        "companies": [f"[[{refs['fabrikam']}|Fabrikam]]"],
        "projects": [f"[[{refs['rollout']}|acme rollout]]"],
    }
    counts = plan.steps["attendees"].counts
    assert (counts["names_unmatched"], counts["names_absent"], counts["names_low_confidence"]) == (1, 1, 1)
    assert plan.steps["attendees"].review["calls_with_unmatched_names"] == [refs["call"]]


# --- (d) titles ---------------------------------------------------------------


def test_slug_titles_take_k_names_and_hand_titles_stay(world: World) -> None:
    refs = world[2]
    plan = _plan(world)

    harness = _change(plan, "titles", refs["harness"])
    assert harness is not None
    assert harness.set == {"title": "Agent harnesses"}
    assert _change(plan, "titles", refs["pilot"]) is None
    assert _change(plan, "titles", refs["zephyr"]) is None


def test_a_call_is_titled_by_its_time_and_project_and_a_journal_by_its_date_and_heading(
    world: World,
) -> None:
    refs = world[2]
    plan = _plan(world)

    call = _change(plan, "titles", refs["call"])
    journal = _change(plan, "titles", refs["journal"])
    assert call is not None
    assert call.set == {"title": "Call 2026-03-15 10:00 · acme rollout"}
    assert journal is not None
    assert journal.set == {"title": "2026-05-07 — Shipped the pilot"}


# --- (e) duplicates -----------------------------------------------------------


def test_duplicates_are_reported_with_the_better_linked_survivor(world: World) -> None:
    refs = world[2]
    plan = _plan(world)

    step = plan.steps["duplicates"]
    assert step.changes == []
    (group,) = step.review["groups"]
    assert group.startswith(f"survivor {refs['contoso_a']} (1 backlinks)")
    assert refs["contoso_b"] in group


# --- (f) links ----------------------------------------------------------------


def test_a_relative_k_link_becomes_an_anchored_link(world: World) -> None:
    refs = world[2]
    plan = _plan(world)

    harness = _change(plan, "links", refs["harness"])
    assert harness is not None
    assert harness.body is not None
    assert f"[[{refs['zephyr']}|zephyr notes]]" in harness.body
    assert "[gone](../999-gone/readme.md)" in harness.body
    assert plan.steps["links"].counts["links_unresolved"] == 1


# --- the command ----------------------------------------------------------------


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _args(c: Components, k: Path, report: Path, *more: str) -> list[str]:
    root = c.layout.vault_root
    return [
        "lift",
        "--vault",
        str(root),
        "--instance",
        "lift",
        "--config",
        str(root.parent / "config"),
        "--source",
        str(k),
        "--report",
        str(report),
        *more,
    ]


def test_a_dry_run_writes_nothing_but_the_report(world: World, tmp_path: Path) -> None:
    c, k, _ = world
    report = tmp_path / "out" / "lift.md"
    roots = {"vault": c.layout.vault_root, "k": k, "config": c.layout.vault_root.parent / "config"}
    trees = {name: _tree(root) for name, root in roots.items()}

    assert migrate.main(_args(c, k, report)) == 0

    assert {name: _tree(root) for name, root in roots.items()} == trees
    text = report.read_text(encoding="utf-8")
    assert "## aliases" in text
    assert "Robin" not in text, "the report names refs, never a person"
    assert "agent-harness" not in text, "the report never prints a folder slug"


def test_apply_writes_one_step_and_keeps_updated(fresh: World, tmp_path: Path) -> None:
    c, k, refs = fresh
    before = _entity(c, refs["harness"])
    assert before.meta is not None

    assert migrate.main(_args(c, k, tmp_path / "lift.md", "--apply", "--step", "aliases")) == 0

    after = _entity(c, refs["harness"])
    assert after.meta is not None
    assert after.fields["aliases"] == ["R42", "R042", "harness", "042-agent-harness"]
    assert after.title == "agent harness", "titles are another step"
    assert after.meta.updated == before.meta.updated, "a maintenance pass is not a content change"


def test_apply_dates_restamps_created(fresh: World, tmp_path: Path) -> None:
    c, k, refs = fresh

    assert migrate.main(_args(c, k, tmp_path / "lift.md", "--apply", "--step", "dates")) == 0

    meta = _entity(c, refs["harness"]).meta
    assert meta is not None
    assert meta.created == datetime(2026, 2, 20, tzinfo=UTC)


def test_apply_attendees_refuses_while_the_vault_types_them_as_text(fresh: World, tmp_path: Path) -> None:
    c, k, refs = fresh
    call_yml = c.layout.ontology_dir / "call.yml"
    call_yml.write_text(call_yml.read_text(encoding="utf-8").replace("list[link[person]]", "list[string]"), encoding="utf-8")

    assert migrate.main(_args(c, k, tmp_path / "lift.md", "--apply", "--step", "attendees")) == 1

    assert not _entity(c, refs["call"]).fields.get("people")


def test_apply_needs_one_step(world: World, tmp_path: Path) -> None:
    c, k, _ = world
    with pytest.raises(SystemExit):
        migrate.main(_args(c, k, tmp_path / "lift.md", "--apply"))


def _entity(c: Components, ref: str) -> Entity:
    """The entity as its file now says — the components are closed; the command wrote."""
    return next(e for e in iter_entities(c.layout.vault_root, c.ontology.schemas) if f"{e.ref.type}/{e.ref.id}" == ref)


# --- (g) bodies ---------------------------------------------------------------

_K_Umbrella Steel = "# Umbrella Steel\n\nClient. Alex engaged as Solutions Architect.\n\n## Notes\n\nStub, expand as context accrues.\n"
_K_RIDES = (
    "# Rides and deliveries\n\nThe local taxi union controls rides in town, so the global apps rarely work.\n\n"
    "## Rides\n\nUse the union's own app for rides; drivers accept card and cash.\n"
)


def _bodies_world(tmp_path: Path) -> tuple[Components, Path, dict[str, str]]:
    k = tmp_path / "k"
    _put(k, "Companies/076-Umbrella Steel/README.md", "---\ntitle: Umbrella Steel\n---\n" + _K_Umbrella Steel)
    _put(k, "Companies/077-rides/README.md", "---\ntitle: Rides\n---\n" + _K_RIDES)
    _put(k, "Companies/078-plain/README.md", "---\ntitle: Plain\n---\n# Plain\n\nOne note.\n")
    c = _vault(tmp_path)
    summary = "Client in life sciences; GenAI-controls presale.\n\n## Statements\n\n- Engagement has been handed off\n\n"
    covered = "The taxi union controls rides in town; global apps rarely work.\n\n## Rides\n\nUse the union's app; card and cash.\n\n"
    refs = {
        "Umbrella Steel": _create(c, "company", "76", "Umbrella Steel", {"k_source": "Companies/076-Umbrella Steel"}, body=summary + _K_Umbrella Steel),
        "rides": _create(c, "company", "77", "Rides", {"k_source": "Companies/077-rides"}, body=covered + _K_RIDES),
        "plain": _create(c, "company", "78", "Plain", {"k_source": "Companies/078-plain"}, body="# Plain\n\nOne note.\n"),
    }
    return c, k, refs


def test_a_summary_the_k_text_covers_is_dropped(tmp_path: Path) -> None:
    c, k, refs = _bodies_world(tmp_path)
    plan = lift.plan(c.layout.vault_root, c.ontology.schemas, k, None)

    rides = _change(plan, "bodies", refs["rides"])
    assert rides is not None
    assert rides.body == _K_RIDES
    assert plan.steps["bodies"].counts["bodies_summary_dropped"] == 1


def test_what_only_the_summary_says_moves_after_the_k_text(tmp_path: Path) -> None:
    c, k, refs = _bodies_world(tmp_path)
    plan = lift.plan(c.layout.vault_root, c.ontology.schemas, k, None)

    Umbrella Steel = _change(plan, "bodies", refs["Umbrella Steel"])
    assert Umbrella Steel is not None
    assert Umbrella Steel.body is not None
    assert Umbrella Steel.body.startswith(_K_Umbrella Steel.rstrip())
    tail = Umbrella Steel.body[len(_K_Umbrella Steel.rstrip()) :]
    assert tail.startswith("\n\n## From the July summary\n\n")
    assert "Client in life sciences; GenAI-controls presale." in tail
    assert "### Statements\n\n- Engagement has been handed off" in tail
    assert Umbrella Steel.body.count("Stub, expand as context accrues.") == 1
    assert plan.steps["bodies"].counts["bodies_summary_kept_in_part"] == 1


def test_a_body_that_is_only_the_k_text_is_left_alone(tmp_path: Path) -> None:
    c, k, refs = _bodies_world(tmp_path)
    plan = lift.plan(c.layout.vault_root, c.ontology.schemas, k, None)

    assert _change(plan, "bodies", refs["plain"]) is None


def test_a_leftover_yaml_header_before_the_k_text_is_no_summary(tmp_path: Path) -> None:
    c, k, _ = _bodies_world(tmp_path)
    c2 = c
    _put(k, "Companies/079-board/README.md", "---\ntitle: Board\n---\n# Board\n\nCandidates for the shelf seller.\n")
    header = "kind: CANDIDATES\nagent: v-originator\nrun: 2026-08-31\n\n"
    ref = _create(
        c2, "company", "79", "Board", {"k_source": "Companies/079-board"}, body=header + "# Board\n\nCandidates for the shelf seller.\n"
    )
    plan = lift.plan(c.layout.vault_root, c.ontology.schemas, k, None)

    assert _change(plan, "bodies", ref) is None
    assert plan.steps["bodies"].counts["bodies_skipped_yaml_header"] == 1


def test_a_summary_part_linking_what_the_k_text_does_not_is_kept(tmp_path: Path) -> None:
    c, k, _ = _bodies_world(tmp_path)
    linked = _create(c, "company", "80", "Union")
    statements = f"## Statements\n\n- [[{linked}|Union]] controls rides in town\n\n"
    ref = _create(c, "company", "81", "Rides two", {"k_source": "Companies/077-rides"}, body=statements + _K_RIDES)
    plan = lift.plan(c.layout.vault_root, c.ontology.schemas, k, None)

    change = _change(plan, "bodies", ref)
    assert change is not None
    assert change.body is not None
    assert f"### Statements\n\n- [[{linked}|Union]] controls rides in town" in change.body


# --- (b) dates, read from the K file itself (dates-from-k-files) ----------------------
#
# The July migration moved a parseable K `created` out of `extra.k_frontmatter` into the
# entity's own `created`, so a dates pass that looked only in `extra` fell back to the K
# add commit: a bulk commit's floor, written over the real date.


def _dated_world(tmp_path: Path) -> World:
    k = tmp_path / "k"
    k.mkdir()
    _git(k, "init", "-q", "-b", "main")
    _put(k, ".gitignore", "Untitled*\n")
    _put(k, "README.md")
    _git(k, "add", "-A")
    _git(k, "commit", "-qm", "root", when="2026-03-01T09:00:00+00:00")
    _put(k, "Calls/2026-03-10/2026-03-10_11-57-39_transcript.md", "---\nkind: call\n---\n[00:00] hello\n")
    _git(k, "add", "-A")
    _git(k, "commit", "-qm", "calls", when="2026-03-14T09:00:00+00:00")
    _put(k, "Decisions/byoai.md", "---\ncreated: 2026-05-09\n---\nWe chose it.\n")
    _put(k, "Inbox/voice-stack.md", "---\ncreated: 2026-05-24\n---\nZoom Pro.\n")
    _git(k, "add", "-A")
    _git(k, "commit", "-qm", "baseline backlog", when="2026-07-14T22:08:21+00:00")
    _put(k, "Untitled 15.md", "The API layer exposes a small surface.\n")  # ignored: no history

    c = _vault(tmp_path)
    home = _create(c, "research", "1", "Positioning")
    refs = {
        "decision": _create(c, "decision", None, "BYOAI as headline positioning", {"k_source": "Decisions/byoai.md"}, parent=home),
        "voice": _create(c, "capture", None, "Voice call stack", {"k_source": "Inbox/voice-stack.md"}, fields={"arrived_at": "2026-07-14"}),
        "untitled": _create(c, "capture", None, "The API layer exposes a small surface", {"k_source": "Untitled 15.md"}),
        "call": _create(
            c,
            "call",
            "2026-03-10_11-57-39_transcript",
            "Call Transcript",
            {"k_source": "Calls/2026-03-10/2026-03-10_11-57-39_transcript.md"},
        ),
        "claim": _create(c, "claim", None, "Runtime-editable schema stored as data", parent=home),
    }
    c.close()
    # A K cutoff stamped `created` after `updated` on entities with no K source at all.
    claim_file = next(c.layout.vault_root.rglob("*runtime-editable-schema*.md"))
    text = claim_file.read_text(encoding="utf-8")
    created_line = next(ln for ln in text.splitlines() if ln.startswith("created:"))
    claim_file.write_text(text.replace(created_line, "created: '2099-10-03T18:15:14Z'"), encoding="utf-8")
    _git(c.layout.vault_root, "init", "-q", "-b", "main")
    _git(c.layout.vault_root, "add", "-A")
    _git(c.layout.vault_root, "commit", "-qm", "what July left")
    return c, k, refs


@pytest.fixture(scope="module")
def dated(tmp_path_factory: pytest.TempPathFactory) -> World:
    return _dated_world(tmp_path_factory.mktemp("dated"))


def _dated_plan(world: World) -> lift.LiftPlan:
    c, k, _ = world

    def born(path: Path) -> datetime | None:
        return datetime(2026, 4, 28, 11, 30, tzinfo=UTC) if path.name == "Untitled 15.md" else None

    return lift.plan(c.layout.vault_root, c.ontology.schemas, k, read_history(k), born=born)


def test_created_comes_from_the_k_files_own_frontmatter(dated: World) -> None:
    """Nothing in `extra` says 2026-05-09; the K file does, and it beats the bulk commit."""
    change = _change(_dated_plan(dated), "dates", dated[2]["decision"])
    assert change is not None
    assert change.created == datetime(2026, 5, 9, tzinfo=UTC)


def test_a_decision_date_comes_from_the_k_files_created(dated: World) -> None:
    change = _change(_dated_plan(dated), "dates", dated[2]["decision"])
    assert change is not None
    assert change.set == {"date": "2026-05-09"}


def test_an_arrival_the_first_pass_set_to_a_bulk_commit_takes_the_earlier_k_date(dated: World) -> None:
    change = _change(_dated_plan(dated), "dates", dated[2]["voice"])
    assert change is not None
    assert change.set == {"arrived_at": "2026-05-24"}


def test_a_capture_with_no_history_arrives_when_its_k_file_was_born(dated: World) -> None:
    plan = _dated_plan(dated)
    change = _change(plan, "dates", dated[2]["untitled"])
    assert change is not None
    assert change.set == {"arrived_at": "2026-04-28"}
    assert plan.steps["dates"].counts["capture.arrived_at_from_k_birth"] == 1


def test_a_call_with_no_recorded_at_takes_the_date_its_id_starts_with(dated: World) -> None:
    """The date only: ids mix `Z` and bare times, so no zone is guessed."""
    change = _change(_dated_plan(dated), "dates", dated[2]["call"])
    assert change is not None
    assert change.set == {"recorded_at": "2026-03-10"}


def test_created_is_never_after_updated(dated: World) -> None:
    c, _, refs = dated
    change = _change(_dated_plan(dated), "dates", refs["claim"])
    claim = _entity(c, refs["claim"])
    assert change is not None
    assert claim.meta is not None
    assert change.created == claim.meta.updated
