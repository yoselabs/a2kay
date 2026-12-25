"""The extraction prompt's rules: what counts as a commitment, and what the model is told to leave out (a2kay-ptj9.16)."""

from __future__ import annotations

from a2kay.bundled_jobs.read_the_call import _EXTRACT


def test_a_doubtful_line_is_left_out_not_included() -> None:
    """The first measured run filed 93 tasks from 3 calls, over a third of them ideas nobody took on."""
    assert "when unclear whether something is an action item, include it" not in _EXTRACT
    assert "when in doubt about an idea, leave it out" in _EXTRACT.lower()


def test_ideas_and_comments_on_a_document_are_not_commitments() -> None:
    text = _EXTRACT.lower()
    assert "suggestion" in text
    assert "comment on a document" in text


def test_one_piece_of_work_is_one_commitment() -> None:
    """A Homebrew install was filed as six tasks, a slide edit as three."""
    text = _EXTRACT.lower()
    assert "once" in text
    assert "steps of one job" in text


def test_unaccepted_means_asked_and_unanswered() -> None:
    assert "unaccepted" in _EXTRACT
    assert "asked of someone" in _EXTRACT


def test_a_small_spoken_aside_is_a_commitment() -> None:
    """The second run dropped "let me look" and "I'm contacting them now": small asides read as steps of a job."""
    text = _EXTRACT.lower()
    assert "let me check" in text
    assert "however small" in text


def test_steps_of_one_job_make_one_commitment_never_none() -> None:
    assert "never none" in _EXTRACT.lower()
