"""The menu-bar worker: the supervisor's blocking calls off the AppKit main thread."""

from __future__ import annotations

import threading

from a2kay.menubar.worker import Worker


def test_a_call_runs_off_the_calling_thread() -> None:
    worker = Worker()
    seen: list[threading.Thread] = []
    assert worker.submit(lambda: seen.append(threading.current_thread()))
    worker.close(timeout=5)
    assert seen and seen[0] is not threading.current_thread()


def test_a_submit_while_busy_is_dropped() -> None:
    worker = Worker()
    release = threading.Event()
    ran: list[str] = []
    assert worker.submit(lambda: (release.wait(5), ran.append("start")))
    assert worker.busy
    assert not worker.submit(lambda: ran.append("supervise"))
    release.set()
    worker.close(timeout=5)
    assert ran == ["start"]
    assert not worker.busy


def test_close_waits_for_the_running_call() -> None:
    worker = Worker()
    release = threading.Event()
    done: list[bool] = []
    worker.submit(lambda: (release.wait(5), done.append(True)))
    threading.Timer(0.2, release.set).start()
    worker.close(timeout=5)
    assert done == [True]


def test_a_failing_call_leaves_the_worker_usable() -> None:
    worker = Worker()

    def boom() -> None:
        msg = "spawn failed"
        raise RuntimeError(msg)

    worker.submit(boom)
    worker.close(timeout=5)
    ran: list[bool] = []
    assert worker.submit(lambda: ran.append(True))
    worker.close(timeout=5)
    assert ran == [True]
