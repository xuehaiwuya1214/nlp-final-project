"""Load each historical runtime as code. Only the input adapter is shared."""

from __future__ import annotations
import copy
import sys

from .common import BASE, PRIOR, LIVE, extract, snapshot, require, read, save


def native_setup(arm):
    # One process per kernel. The current transport is imported before
    # changing sys.path, keeping one usage ledger and one thinking policy.
    if arm in ("prior", "live"):
        folder = extract({"prior": PRIOR, "live": LIVE}[arm])
        sys.path.insert(0, str(folder))
    else:
        folder = BASE
    import engine

    require(engine.ROOT == folder, "wrong engine module, run each arm in a fresh interpreter")
    if arm == "prior":
        return engine.Game
    from live import LiveGame

    return LiveGame


def prior_start(game, data):
    """Load the common opening, private cards, materials and starting positions.

    The former controller still uses its own action implementation, clock,
    dialogue arbitration and completion logic. No patched method is invoked.
    """
    from agents import Character
    from world import Task

    game.book.__dict__.update(copy.deepcopy(data["ingredients"]))
    game.data = game.book.scenario
    game.places = copy.deepcopy(data["places"])
    game.transit = {k: tuple(row["transit"]) for k, row in data["actors"].items() if row["transit"]}
    game.tasks = [Task(**t) for t in data["tasks"]]
    game.serial = data["serial"]
    game.story = copy.deepcopy(data["start_story"])
    for who, person in data["actors"].items():
        if who not in game.people:
            game.people[who] = Character(game.book, who, game.broker)
        agent = game.people[who]
        agent.card = game.book.actor_view(who)
        agent.personal = {row["token"]: row for mode in ("memory", "cover") for row in agent.card[mode]}
        agent.opening = person["heard"][:]
        agent.route, agent.loc = person["route"][:], person["location"]
        require(person["card"] == agent.card, "mismatched prior role")
    require(game.h is game.people["holmes"] and game.h.ledger.book is game.book, "bad binding")
    require(not game.stage and not game.known(), "unexpected initial material")


def make_game(cls, arm, data, client, tag, strategy="react"):
    def offline(*args, **kw):
        raise RuntimeError("This command is offline")

    game = cls(data["case"], ask=client or offline, strategy=strategy, tag=tag, strict=True)
    if arm == "prior":
        prior_start(game, data)
    else:
        require(snapshot(game) == data, "initial state changed")
    return game


def marker(g):
    ok = [i for i, goal in enumerate(g.outcomes) if goal["correct"] and g.supported(goal)]
    return {
        "step": g.turns,
        "verified": len(g.known()),
        "can_solve": bool(ok),
        "concluded": g.done,
        "correct": g.solved is True,
        "outcome": g.outcome,
    }


def native_run(cls, arm, data, client, folder, tag, record, max_steps, long_run, strategy="react"):
    game = make_game(cls, arm, data, client, tag, strategy)
    if client is None:
        return
    tape = folder / "tape.json"
    steps = []
    if tape.exists():
        raw = read(tape)
        game.broker.tape = raw["calls"]
        game.broker.output.update(raw["calls"])
        game.broker.failures.extend(raw["failures"])
        for _ in range(raw["steps"]):
            game.step()
            steps.append(marker(game))
        require(sum(game.broker.counts.values()) == len(game.broker.tape), "call mismatch on resume")
        game.broker.tape = None
        if game.turns and record(game.stage, units=game.turns, progress=steps) and not long_run:
            return
    while not game.done and game.turns < max_steps:
        game.step()
        steps.append(marker(game))
        save(tape, dict(steps=game.turns, failures=game.broker.failures, calls=game.broker.output))
        save(
            folder / "private.json",
            dict(
                events=game.events,
                notes=game.notes,
                issues=game.problems,
                known=sorted(game.known()),
                flags=game.flags,
            ),
        )
        if record(game.stage, units=game.turns, progress=steps) and not long_run:
            return
