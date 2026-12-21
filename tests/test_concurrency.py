"""Several threads and processes working on the same project at once."""
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from chain import with_docs

from agentic_project import WorkflowError, create_or_get_project

WORKERS = 8


def together(*actions):
    """Run the actions in threads released at the same instant; return their results."""
    barrier = threading.Barrier(len(actions))

    def run(action):
        barrier.wait(timeout=30)
        return action()

    with ThreadPoolExecutor(len(actions)) as pool:
        return [f.result(timeout=60) for f in [pool.submit(run, a) for a in actions]]


def python(code):
    return subprocess.Popen(
        [sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )


# -- threads -------------------------------------------------------------------
def test_tasks_created_by_threads_are_all_kept():
    def work():
        project = create_or_get_project("P")  # creation itself is a race
        return [project.create_task(f"by {threading.get_ident()} {n}").index for n in range(5)]

    indexes = sorted(i for done in together(*[work] * WORKERS) for i in done)
    tasks = create_or_get_project("P").tasks
    assert indexes == list(range(5 * WORKERS)) == [t.index for t in tasks]
    assert all(t.name == t.content for t in tasks)


def test_task_states_changed_by_threads_are_all_kept():
    p = create_or_get_project("P")
    tasks = [p.create_task(str(n)) for n in range(WORKERS)]
    together(*[t.mark_as_done for t in tasks])
    assert all(t.is_done for t in tasks)


def test_stories_created_by_threads_have_distinct_identifiers():
    p = with_docs()

    def work():
        return [p.create_story("proprietes", "x", "", ["PROP-01"]).id for _ in range(4)]

    created = [i for done in together(*[work] * WORKERS) for i in done]
    assert len(set(created)) == 4 * WORKERS == len(p.stories)


def test_only_one_thread_starts_a_story():
    p = with_docs()
    for _ in range(5):
        story = p.create_story("proprietes", "x", "", ["PROP-01"])

        def start(story=story):
            try:
                story.start()
            except WorkflowError:
                return False
            return True

        assert sum(together(*[start] * WORKERS)) == 1


def test_reading_while_stories_are_archived():
    p = with_docs()
    stories = [p.create_story("proprietes", "x", "", ["PROP-01"]) for _ in range(20)]
    for story in stories:
        story.start()
        story.mark_as_done()

    def archive():
        for story in stories:
            story.archive()

    def read():
        for _ in range(10):
            assert len(p.stories) == 20
            assert [q.code for q in p.check()] == ["rule-without-story", "large-rule"]
            assert all(s.is_done for s in stories)

    together(archive, read, read)


def test_lock_groups_several_calls():
    p = create_or_get_project("P")
    p.write_prd("# Besoins\n")

    def add_need():
        for _ in range(3):
            with p.lock():
                line = f"- **{p.next_id('PRD')}** [active]: Un besoin.\n"
                p.write_prd(p.prd.body + line)

    together(*[add_need] * WORKERS)
    assert len(p.needs) == 3 * WORKERS and p.check("prd") == []


def test_needs_added_by_threads_are_all_kept():
    p = create_or_get_project("P")
    p.write_prd([])
    added = together(*[lambda n=n: p.prd.update([f"a{n}", f"b{n}"]) for n in range(WORKERS)])
    assert sorted(i for ids in added for i in ids) == [n.id for n in p.needs]
    assert len(p.needs) == 2 * WORKERS


def test_lock_is_released_after_an_error_and_can_be_nested():
    p = create_or_get_project("P")
    with pytest.raises(RuntimeError):
        with p.lock(), create_or_get_project("P").lock():
            p.create_task("a")
            raise RuntimeError
    together(lambda: p.create_task("b"))
    assert len(p.tasks) == 2


def test_a_locked_project_makes_only_its_own_users_wait():
    p, other = create_or_get_project("P"), create_or_get_project("Q")
    with ThreadPoolExecutor(2) as pool:
        with p.lock():
            pool.submit(other.create_task, "free").result(timeout=30)
            waiting = pool.submit(p.create_task, "waits")
            time.sleep(0.2)
            assert not waiting.done()
        waiting.result(timeout=30)


def test_locking_leaves_no_file_behind(root):
    p = create_or_get_project("P")
    with p.lock():
        pass
    if os.name == "posix":
        assert sorted(x.name for x in root.rglob("*")) == ["P", "project.json", "tasks"]


# -- processes -----------------------------------------------------------------
def test_processes_do_not_overwrite_each_other():
    p = with_docs()
    code = (
        "from agentic_project import create_or_get_project\n"
        "p = create_or_get_project('monopoly')\n"
        "input()\n"
        "for n in range(8):\n"
        "    p.create_task('x')\n"
        "    p.create_story('proprietes', 'x', '', ['PROP-01'])\n"
    )
    workers = [python(code) for _ in range(4)]
    for worker in workers:
        worker.stdin.write("\n")
        worker.stdin.flush()
    for worker in workers:
        worker.communicate(timeout=60)
        assert worker.returncode == 0
    assert len(p.tasks) == len(p.stories) == 32


def test_lock_of_a_killed_process_is_released():
    p = create_or_get_project("P")
    holder = python(
        "from agentic_project import create_or_get_project\n"
        "with create_or_get_project('P').lock():\n"
        "    print('held', flush=True)\n"
        "    input()\n"
    )
    assert holder.stdout.readline() == "held\n"
    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(p.create_task, "after")
        time.sleep(0.2)
        blocked = not waiting.done()
        holder.kill()
        holder.communicate(timeout=30)
        waiting.result(timeout=30)
    assert blocked and len(p.tasks) == 1


@pytest.mark.skipif(not hasattr(os, "fork"), reason="needs fork")
@pytest.mark.filterwarnings("ignore:.*fork.*:DeprecationWarning")
def test_forked_child_does_not_inherit_the_lock():
    p = create_or_get_project("P")
    with p.lock():
        pid = os.fork()
        if pid == 0:  # the child must wait for its parent, then get its turn
            try:
                p.create_task("child")
                os._exit(0)
            finally:
                os._exit(1)
        time.sleep(0.3)
        assert p.tasks == []
        p.create_task("parent")
    deadline = time.monotonic() + 30
    while (status := os.waitpid(pid, os.WNOHANG))[0] == 0 and time.monotonic() < deadline:
        time.sleep(0.02)
    if status[0] == 0:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
        pytest.fail("the child never got the lock")
    assert status[1] == 0 and [t.name for t in p.tasks] == ["parent", "child"]
