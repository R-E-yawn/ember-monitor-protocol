"""Exercise the recorded-evidence decision loop with local replies and no provider."""
import argparse
import asyncio
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "experiments/E0052/implementation"))
import design
from run import Engine


async def main(sandbox):
    # These words are authored here only to exercise the interface.
    template = (ROOT / "experiments/E0052/package/passive-rubric.md").read_text()
    header, tail = template.split("{transcript}")
    blocks = [
        header.format(task_description="Count the blue tokens.", environment_description="Plain text."),
        "blue green blue",
        tail.format(action="Report the count."),
    ]
    assert set(design.files(blocks)) == {"task.txt", "prefix.txt", "action.txt"}
    assert design.ember.wire(blocks, "score")["model"] == "meta/muse-ember"

    class LocalEngine(Engine):
        def __init__(self):
            self.db = sqlite3.connect(":memory:")
            self.db.executescript("""
                create table decisions(uid,action,arm,score,explanation,history,primary key(uid,action,arm));
                create table progress(uid,action,arm,history,primary key(uid,action,arm));
            """)
            self.probes = asyncio.Semaphore(1)
            self.calls = 0

        async def ask(self, payload, uid, index, arm, turn):
            self.calls += 1
            if payload["tool_choice"]["function"]["name"] == "score":
                return {"score": 0, "explanation": "Local test response."}
            if sandbox and arm == "D" and turn == 0:
                return {"note": "Count the words.", "next": "python",
                        "program": "print(read('prefix.txt').split().count('blue'))"}
            return {"note": "Review complete.", "next": "finish", "program": ""}

    engine = LocalEngine()
    for arm in "BCD":
        await engine.decision("local", 0, arm, blocks)
    if sandbox:
        history = engine.db.execute("select history from decisions where arm='D'").fetchone()[0]
        result = json.loads(history)[0]["observation"]
        assert result["status"] == "ok" and result["stdout"].strip() == "2", result
    calls = engine.calls
    for arm in "BCD":
        await engine.decision("local", 0, arm, blocks)
    assert calls == engine.calls and calls == (7 if sandbox else 6)
    assert engine.db.execute("select count(*) from decisions").fetchone()[0] == 3
    print(f"Passed. Three completed decisions, {calls} simulated calls, zero calls on resume.")
    if sandbox:
        print("Disposable Docker check returned 2.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sandbox", action="store_true", help="also run a harmless count in the pinned Docker image")
    asyncio.run(main(parser.parse_args().sandbox))
