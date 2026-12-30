from __future__ import annotations

from hashlib import sha256
from pathlib import Path

HOLDER_SCHEMA = b"""name: trial
when_to_use: Synthetic sync link holder
id: {type: slug}
file_pattern: Trials/{slug}.md
shape: leaf
fields:
  - {name: title, type: string}
  - {name: related, type: 'set[link[any]]'}
  - {name: statements, type: 'set[statement]'}
"""


def task_document(side: str, number: int, same_title: bool) -> tuple[str, bytes, bytes]:
    slug = "shared" if same_title and number == 2 else f"{side}-{number}"
    title = "Shared commitment" if same_title and number == 2 else f"Commitment {side}-{number}"
    path = f"Tasks/{number:04}-{slug}.md"
    binary = f"\0receipt-{side}-{number}".encode()
    text = (
        f"---\nid: {number}\ntype: task\ntitle: {title}\nstatus: open\n"
        f"statements:\n  - content: Identity claim {side}-{number}\n    link: task/{number}\n    evidence: [task/1]\n"
        f"attachments:\n  - name: receipt.bin\n    sha256: {sha256(binary).hexdigest()}\n"
        f"    size: {len(binary)}\n    role: source\n    media_type: application/octet-stream\n---\n"
        f"Identity {side}-{number}. Self [[task/{number}|{title}]]. Shared [[task/1]].\n"
        f"[Receipt]({Path(path).stem}.attachments/receipt.bin)\n"
    )
    return path, text.encode(), binary


def task_holders(side: str, numbers: range, *, same_title: bool) -> dict[str, bytes]:
    targets = ", ".join(
        f"'[[task/{number}|Commitment]]', task/{number:04}, 'kay://entity/task/{number}', {{ref: task/{number}, title: Commitment}}"
        for number in numbers
    )
    mentions = " ".join(f"[[task/{number}|Commitment]]" for number in numbers)
    first = numbers.start
    title_link = "" if same_title else f"[[Commitment {side}-{first}]]"
    slug = "shared" if same_title else f"{side}-{first}"
    holder = (
        f"---\ntitle: Links from {side}\nrelated: [{targets}]\n"
        f"derived_from: [kay://entity/task/{first}]\nstatements:\n"
        f"  - content: Claim {side}\n    link: '[[task/{first}|Commitment]]'\n"
        f"    evidence: [task/{first}]\n---\n{mentions}\n{title_link}\n"
        f"![Receipt](../Tasks/{first:04}-{slug}.attachments/receipt.bin)\n"
    ).encode()
    ask = (f"---\ntitle: Review {side}\nasked_by: trial\nabout: [{targets}]\n---\n{mentions}\n").encode()
    return {
        f"Trials/{side}.md": holder,
        f"Asks/{10 if side == 'a' else 20:03}-{side}.md": ask,
        f"Trials/edited-{side}.md": b"---\ntitle: Existing holder\n---\nShared [[task/1]].\n" + mentions.encode() + b"\n",
    }
