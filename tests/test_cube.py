"""Run with: uv run tests/test_cube.py"""
import random

from rubik_resolver.cube import FACES, SOLVED, apply, fill, from_text, piece, scramble, slots, to_text, validate
from rubik_resolver.solver import SIDES, Solver, named, solve


def swap(state, a, b):
    s = list(state)
    for i, j in zip(a, b):
        s[i], s[j] = s[j], s[i]
    return "".join(s)


def test_moves():
    for face in FACES:
        assert apply(SOLVED, [face]) != SOLVED
        assert apply(SOLVED, [face] * 4) == SOLVED
        assert apply(SOLVED, [face, face + "'"]) == SOLVED
        assert apply(SOLVED, [face, face]) == apply(SOLVED, [face + "2"])
    for n in range(1, 7):
        assert (apply(SOLVED, "R U R' U' " * n) == SOLVED) == (n == 6)
    # Clockwise U brings the right face's top row to the front.
    assert apply(SOLVED, "U")[18:21] == "RRR"
    # Clockwise R brings the front's right column to the top.
    assert apply(SOLVED, "R")[2:9:3] == "FFF"


def test_validation():
    assert validate(SOLVED) == []
    uf, ur, ufr = piece("U", "F"), piece("U", "R"), piece("U", "F", "R")
    bad = {
        "still need a color: 1.": SOLVED[:-1] + " ",
        "center": swap(SOLVED, [4], [13]),
        "must be 9": "R" + SOLVED[1:],
        "No real piece": swap(SOLVED, [uf[0]], [piece("D", "F")[1]]),
        "appears 2 times": swap(SOLVED, [ur[1]], [piece("D", "F")[1]]),
        "flipped": swap(SOLVED, uf[:1], uf[1:]),
        "twisted": swap(swap(SOLVED, ufr[:1], ufr[1:2]), ufr[1:2], ufr[2:]),
        "swapped": swap(SOLVED, uf, ur),
        # A mirrored corner has the right colors in an impossible order.
        "real piece": swap(SOLVED, ufr[:1], ufr[1:2]),
    }
    for expected, state in bad.items():
        assert expected in " ".join(validate(state)), (expected, validate(state))


def target_exists(target):
    return any(set(target) == set(place) for places in slots() for place in places)


def test_solver(count=1000):
    rng = random.Random(1)
    lengths = []
    for _ in range(count):
        state = apply(SOLVED, scramble(rng=rng))
        assert validate(state) == []
        steps = solve(state)
        assert apply(state, [step.move for step in steps]) == SOLVED
        now = state
        for n, step in enumerate(steps):
            assert step.stage and step.why
            # The pieces really are at their goal when the text changes.
            now = apply(now, [step.move])
            if n + 1 == len(steps) or (steps[n + 1].why, steps[n + 1].targets) != (step.why, step.targets):
                assert len(step.goals) == len(step.targets)
                for goal in step.goals:
                    assert any({now[i] for i in piece(*goal)} == set(target) for target in step.targets)
                # Each sticker lands where its path says: the colors in order, A2 first.
                assert "".join(now[i] for i in step.landings) == "".join(step.targets), step
            assert all(target_exists(target) for target in step.targets) and step.targets, step
            # The marked piece is the one the text names, if it names one.
            if len(step.targets) == 1 and ("-" in step.why):
                assert named(step.targets[0]) in step.why, step
        lengths.append(len(steps))
    print(f"{count} scrambles solved; moves min {min(lengths)}, "
          f"average {sum(lengths) / count:.0f}, max {max(lengths)}")


def test_fill(count=200):
    """Filling in must never contradict the real cube, and must refuse impossible ones."""
    rng = random.Random(3)
    clicks = []
    blank = "".join(c if i % 9 == 4 else " " for i, c in enumerate(SOLVED))
    assert fill(blank) == blank
    for _ in range(count):
        target = apply(SOLVED, scramble(rng=rng))
        painted, shown = blank, blank
        order = rng.sample(range(54), 54)
        used = 0
        for i in order:
            if shown[i] == " ":
                painted = painted[:i] + target[i] + painted[i + 1:]
                shown = fill(painted)
                used += 1
                assert shown and all(a in (" ", b) for a, b in zip(shown, target))
        assert shown == target
        clicks.append(used)
    uf = piece("U", "F")
    assert fill("".join("U" if i in uf else c for i, c in enumerate(blank))) is None  # yellow twice
    print(f"painting takes {min(clicks)} to {max(clicks)} stickers instead of 48")


def test_files():
    for state in (SOLVED, apply(SOLVED, "R U F2 L'"), "".join(c if i % 3 else " " for i, c in enumerate(SOLVED))):
        if state[4] == "U":
            assert from_text(to_text(state)) == state
    good = to_text(SOLVED)
    for bad in ("", "hello", good[:-3], good + good, good.replace("R", "X"), good.lower(),
                to_text("U" * 54), good.replace("U UUUUUUUUU", "U UUUU.UUUU")):
        try:
            from_text(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad!r}")


def test_explanations(count=1000):
    """The reasons make claims about what a sequence achieves. Check them."""
    rng = random.Random(2)
    seen = set()

    def run(solver, stage):
        """Yield (reason, state before, state after) for each sequence of a stage."""
        log, do = [], solver.do
        def record(algorithm, why, *targets):
            before = solver.state
            do(algorithm, why, *targets)
            log.append((why, before, solver.state))
        solver.do = record
        stage()
        solver.do = do
        return log

    def shape(state):
        up = [f for f in SIDES if state[piece("U", f)[0]] == "U"]
        if len(up) != 2:
            return {0: "a dot", 4: "cross"}[len(up)]
        return "a line" if (SIDES.index(up[0]) - SIDES.index(up[1])) % 2 == 0 else "an L"

    def matches(state):
        return [f for f in SIDES if "".join(state[i] for i in piece("U", f)) == "U" + f]

    def placed(state):
        corners = [("U", f, SIDES[(n + 1) % 4]) for n, f in enumerate(SIDES)]
        return [c for c in corners if {state[i] for i in piece(*c)} == set(c)]

    for _ in range(count):
        solver = Solver(apply(SOLVED, scramble(rng=rng)))
        solver.white_cross()
        solver.white_corners()
        solver.middle_edges()
        for why, before, after in run(solver, solver.yellow_cross):
            assert f"form {shape(before)}." in why
            assert shape(after) == {"a dot": "an L", "an L": "a line", "a line": "cross"}[shape(before)]
            seen.add(shape(before))
        for why, before, after in run(solver, solver.yellow_edges):
            best = max((matches(apply(after, ["U"] * n)) for n in range(4)), key=len)
            if "swaps the other two" in why:
                assert len(matches(after)) == 4
                seen.add("neighbors")
            elif "opposite each other" in why:
                assert len(best) == 2 and (SIDES.index(best[0]) - SIDES.index(best[1])) % 2 == 1
                seen.add("opposite")
        for why, before, after in run(solver, solver.place_yellow_corners):
            if "always puts one" in why:
                assert not placed(before) and placed(after)
                seen.add("no corner")
            else:
                assert set(placed(before)) <= set(placed(after))
                seen.add("one corner")
    assert len(seen) == 7, seen


if __name__ == "__main__":
    test_moves()
    test_validation()
    test_solver()
    test_fill()
    test_files()
    test_explanations()
    print("All checks passed")
