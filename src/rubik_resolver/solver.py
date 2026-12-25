"""Beginner layer-by-layer solver: white (D) first, yellow (U) last.

The cube is never turned over, so every move names a fixed face.
"""
from itertools import groupby
from typing import NamedTuple

from rubik_resolver.cube import COLORS, FACES, SOLVED, apply, destinations, piece, slots, turn, validate

SIDES = "FRBL"  # each side's right-hand neighbor comes next
SIDE_NAMES = {"F": "front", "R": "right", "B": "back", "L": "left"}


class Step(NamedTuple):
    move: str
    stage: str
    why: str = ""
    targets: tuple = ()  # colors of the pieces this move is about, such as ("DF",)
    goals: tuple = ()  # places where those pieces end up once this reason is done
    landings: tuple = ()  # the sticker each color of those pieces ends on, in the order of tracks()


def right_of(front, steps=1):
    return SIDES[(SIDES.index(front) + steps) % 4]


def seen_from(front, algorithm):
    """Rewrite an algorithm meant for F in front, as if `front` were in front."""
    return " ".join(right_of(front, SIDES.index(m[0])) + m[1:] if m[0] in SIDES else m
                    for m in algorithm.split())


def named(faces):
    """The colors of a piece, white or yellow first: "white-green-orange"."""
    return "-".join(COLORS[face] for face in sorted(faces, key=lambda f: f not in "UD"))


def join(steps):
    """Merge consecutive turns of one face: R R -> R2, R R' -> nothing.

    Only turns with the same reason, so what is played matches what is explained.
    """
    result = []
    for step in steps:
        amount = {"": 1, "2": 2, "'": 3}[step.move[1:]]
        if result and (result[-1][0].move[0], result[-1][0].why) == (step.move[0], step.why):
            amount += result.pop()[1]
        if amount % 4:
            result.append((step, amount % 4))
    return [step._replace(move=step.move[0] + ("", "", "2", "'")[amount]) for step, amount in result]


def find(state, targets):
    """The places where these pieces are now, in the same order."""
    return tuple(place for target in targets for places in slots() for place in places
                 if {state[i] for i in piece(*place)} == set(target))


def tracks(state, targets):
    """The sticker showing each color of these pieces now: the first color of the first piece, then the next..."""
    return tuple(next(i for i in piece(*place) if state[i] == face)
                 for target, place in zip(targets, find(state, targets)) for face in target)


def add_goals(state, steps):
    """Play each run of moves that share a reason to its end, to see where its pieces go."""
    result = []
    for _, run in groupby(steps, key=lambda step: (step.why, step.targets)):
        run = list(run)
        state = apply(state, [step.move for step in run])
        result += [step._replace(goals=find(state, step.targets), landings=tracks(state, step.targets))
                   for step in run]
    return result


class Solver:
    def __init__(self, state):
        self.state = state
        self.stage = ""
        self.steps = []

    def do(self, algorithm, why, *targets):
        for move in algorithm.split():
            self.state = turn(self.state, move)
            self.steps.append(Step(move, self.stage, why, targets))

    def colors(self, *faces):
        return "".join(self.state[i] for i in piece(*faces))

    def solved(self, *faces):
        return self.colors(*faces) == "".join(faces)

    def turn_top_until(self, done, why, *targets):
        for _ in range(4):
            if done():
                return
            self.do("U", why, *targets)
        raise RuntimeError("Solver bug: no top turn fits")

    def white_cross(self):
        # Daisy: bring the four white edges around the yellow center.
        for _ in range(12):
            whites = [(i, self.colors(*place)) for place in slots()[0] for i in piece(*place)
                      if self.state[i] == "D" and FACES[i // 9] != "U"]
            if not whites:
                break
            # A single side turn that lifts a white sticker onto the top, if there is one.
            lifts = [(side + suffix, edge) for i, edge in whites for side in SIDES for suffix in ("", "'", "2")
                     if FACES[destinations(side + suffix)[i] // 9] == "U"]
            if lifts:
                move, edge = lifts[0]
                why = (f"First, gather the four white edges around the yellow center. {move} brings "
                       f"the {named(edge)} edge up with its white side on top.")
            else:
                # Otherwise turn its own face, which makes a lift possible next time.
                i, edge = whites[0]
                move = FACES[i // 9]
                why = (f"One turn can't bring the {named(edge)} edge up with white on top. Turning the "
                       f"{SIDE_NAMES[move]} face moves it to the middle layer, and from there it can.")
            self.turn_top_until(
                lambda: self.colors("U", move[0])[0] != "D",
                f"The next turn moves the {SIDE_NAMES[move[0]]} face, which would knock out a white edge that "
                f"is already on top. Turn the top first to move that edge out of the way.",
                self.colors("U", move[0]))
            self.do(move, why, edge)
        # Match each petal with its center and turn it down.
        for side in SIDES:
            edge, center = named("D" + side), COLORS[side]
            self.turn_top_until(lambda: self.colors("U", side) == "D" + side,
                                f"Turn the top until the {edge} edge touches the {center} center.", "D" + side)
            self.do(side + "2", f"The {edge} edge matches the {center} center, so a half turn takes it "
                                f"down to its place next to the white center.", "D" + side)

    def white_corners(self):
        for front in SIDES:
            right = right_of(front)
            if self.solved("D", front, right):
                continue
            wanted = {"D", front, right}
            corner = named("D" + front + right)
            for f in SIDES:  # stuck in the bottom layer: lift it out
                if set(self.colors("D", f, right_of(f))) == wanted:
                    trick = seen_from(f, "R U R' U'")
                    self.do(trick, f"The {corner} corner is in the bottom layer, but in the wrong place or "
                                   f"twisted. {trick} lifts it to the top so it can go in correctly.",
                            "D" + front + right)
            self.turn_top_until(
                lambda: set(self.colors("U", front, right)) == wanted,
                f"Turn the top until the {corner} corner is above its place, between the "
                f"{COLORS[front]} and {COLORS[right]} centers.", "D" + front + right)
            trick = seen_from(front, "R U R' U'")
            for _ in range(6):
                if self.solved("D", front, right):
                    break
                self.do(trick, f"The {corner} corner is above its place. Repeat {trick} until it sits at the "
                               f"bottom with white facing down. The rest of the white layer stays solved.",
                        "D" + front + right)

    def middle_edges(self):
        for _ in range(8):
            if all(self.solved(f, right_of(f)) for f in SIDES):
                return
            ready = [f for f in SIDES if "U" not in self.colors("U", f)]
            if not ready:  # all stuck in the middle: push one out
                stuck = next(f for f in SIDES if not self.solved(f, right_of(f)))
                edge = named(self.colors(stuck, right_of(stuck)))
                self.do(seen_from(stuck, "U R U' R' U' F' U F"),
                        f"Every top edge has yellow, so none belongs in the middle layer. The {edge} edge is in "
                        f"the middle but wrong: put a yellow edge in its place to push it up to the top.",
                        self.colors(stuck, right_of(stuck)))
                continue
            top, front = self.colors("U", ready[0])
            edge = named(front + top)
            self.turn_top_until(
                lambda: self.colors("U", front) == top + front,
                f"The {edge} edge has no yellow, so it belongs in the middle layer. Turn the top until its "
                f"{COLORS[front]} side touches the {COLORS[front]} center.", front + top)
            to_right = top == right_of(front)
            trick = seen_from(front, "U R U' R' U' F' U F" if to_right else "U' L' U L U F U' F'")
            self.do(trick, f"The {edge} edge has {COLORS[top]} on top, so it must go down toward the "
                           f"{COLORS[top]} center. {trick} puts it there and repairs the white corner it moves.",
                    front + top)

    def yellow_cross(self):
        for _ in range(4):
            up = [f for f in SIDES if self.colors("U", f)[0] == "U"]
            if len(up) == 4:
                return
            # Hold a line left-right, or an L at the back and left; a dot any way.
            front = next((f for f in SIDES if right_of(f, 3) in up
                          and (right_of(f, 1) in up or right_of(f, 2) in up)), "F")
            shape = "a dot" if not up else "a line" if right_of(up[0], 2) in up else "an L"
            trick = seen_from(front, "F R U R' U' F'")
            self.do(trick, f"The yellow edges on top form {shape}. {trick} turns a dot into an L, an L into a "
                           f"line, and a line into the yellow cross.",
                    *(self.colors("U", f) for f in SIDES if f not in up))

    def yellow_edges(self):
        def matching():
            return [f for f in SIDES if self.solved("U", f)]

        for _ in range(4):
            self.turn_top_until(lambda: len(matching()) >= 2,
                                "Turn the top until at least two edges of the yellow cross match their side centers.",
                                *("U" + f for f in SIDES))
            good = matching()
            if len(good) == 4:
                return
            # Hold two neighbors at the back and right; opposite ones any way.
            front = next((f for f in SIDES if right_of(f, 1) in good and right_of(f, 2) in good), None)
            pair = " and ".join(COLORS[f] for f in good)
            trick = seen_from(front or "F", "R U R' U R U2 R' U")
            self.do(trick, f"The {pair} sides match and are next to each other. {trick} swaps the other two edges."
                    if front else
                    f"The {pair} sides match but are opposite each other. {trick} rearranges the edges so that "
                    f"two neighbors match, which the next round can finish.",
                    *(self.colors("U", f) for f in SIDES if f not in good))

    def place_yellow_corners(self):
        for _ in range(4):
            good = [f for f in SIDES if set(self.colors("U", f, right_of(f))) == {"U", f, right_of(f)}]
            if len(good) == 4:
                return
            front = good[0] if good else "F"
            trick = seen_from(front, "U R U' L' U R' U' L")
            self.do(trick, f"The {named('U' + front + right_of(front))} corner is already in its place, even if "
                           f"twisted. {trick} leaves it there and moves the other three around."
                    if good else
                    f"No yellow corner is in its place yet. {trick} moves three corners around, "
                    f"which always puts one in place.",
                    *(self.colors("U", f, right_of(f)) for f in SIDES if f != front))

    def twist_yellow_corners(self):
        trick = "R' D' R D"
        for _ in range(4):
            colors = self.colors("U", "F", "R")
            corner = named(colors)
            for _ in range(4):
                if self.colors("U", "F", "R")[0] == "U":
                    break
                self.do(trick, f"The {corner} corner is twisted. Repeat {trick} until its yellow side is on top. "
                               f"The lower layers look mixed up, but they come back after the last corner.",
                        colors)
            corners = [self.colors("U", f, right_of(f)) for f in SIDES]
            twisted = [corner for corner in corners if corner[0] != "U"]
            self.do("U", "Every corner now has yellow on top. Turn the top to line it up with the sides."
                    if not twisted else
                    "Turn only the top to bring the next twisted corner to the front right. "
                    "Don't turn the whole cube.", *(twisted[:1] or corners))


def solve(state):
    """Return the list of Steps. Raises ValueError if the cube is impossible."""
    errors = validate(state)
    if errors:
        raise ValueError("\n".join(errors))
    solver = Solver(state)
    result = []
    for solver.stage, run in (
        ("White cross", solver.white_cross),
        ("White corners", solver.white_corners),
        ("Middle-layer edges", solver.middle_edges),
        ("Yellow cross", solver.yellow_cross),
        ("Align yellow edges", solver.yellow_edges),
        ("Position yellow corners", solver.place_yellow_corners),
        ("Orient yellow corners", solver.twist_yellow_corners),
    ):
        solver.steps = []
        run()
        result += join(solver.steps)
    if apply(state, [step.move for step in result]) != SOLVED:
        raise RuntimeError(f"Solver bug: did not solve {state}")
    return add_goals(state, result)
