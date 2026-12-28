from __future__ import annotations

from a2kay.core.writes.read_only import read_only

_PITCH_HEAD = (
    "Personal knowledge base of typed entities, addressed type/id. Use find to search and read to inspect; "
    "intro discovers plugins, kinds and focused views. Discovery advertises capabilities, not stored data."
)
_FEEDBACK = " Report friction with feedback."
_SKILLS = (
    ' a2kay skills are the skill kind: find(type="skill", text=<the task>) ranks them and '
    'read(ref="skill/<name>") loads one when the user names it or the task matches; the client\'s own skills are separate and '
    "the client loads them."
)
_PITCH = _PITCH_HEAD + _FEEDBACK + _SKILLS
_READ_ONLY_PITCH = _PITCH_HEAD + _SKILLS
PITCH_MAX = 600


def connect_pitch(web_url: str | None = None) -> str:
    pitch = _READ_ONLY_PITCH if read_only() else _PITCH
    if web_url is None:
        return pitch
    return f"{pitch} Name an entity in a reply as [type/id]({web_url}/e/type/id)."
