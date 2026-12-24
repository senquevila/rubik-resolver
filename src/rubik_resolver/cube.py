"""Rubik's cube model: 54 stickers, moves, scramble and validation.

A state is a string of 54 letters, 9 per face in the order of FACES, each face
read left to right, top to bottom on the unfolded cube. A letter names the face
whose center has that color, so the solved cube is "UUUUUUUUURRR...".
Axes: x = right, y = up, z = toward the viewer.
"""
import random
from collections import Counter
from functools import cache

FACES = "URFDLB"
# How to hold the cube: yellow on top, green in front.
COLORS = {"U": "yellow", "R": "orange", "F": "green", "D": "white", "L": "red", "B": "blue"}
SOLVED = "".join(face * 9 for face in FACES)
# face: (outward normal, direction of "right" and of "down" on the unfolded cube)
GEOMETRY = {
    "U": ((0, 1, 0), (1, 0, 0), (0, 0, 1)),
    "R": ((1, 0, 0), (0, 0, -1), (0, -1, 0)),
    "F": ((0, 0, 1), (1, 0, 0), (0, -1, 0)),
    "D": ((0, -1, 0), (1, 0, 0), (0, 0, -1)),
    "L": ((-1, 0, 0), (0, 0, 1), (0, -1, 0)),
    "B": ((0, 0, -1), (-1, 0, 0), (0, -1, 0)),
}
# Sticker i is (position of its piece, direction it faces).
STICKERS = [
    (tuple(n + (col - 1) * r + (row - 1) * d for n, r, d in zip(*GEOMETRY[face])), GEOMETRY[face][0])
    for face in FACES for row in range(3) for col in range(3)
]
INDEX = {sticker: i for i, sticker in enumerate(STICKERS)}
MOVES = [face + suffix for face in FACES for suffix in ("", "'", "2")]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def rotate(v, axis):
    """Turn v 90 degrees clockwise, as seen looking at the face `axis` points out of."""
    return tuple(dot(v, axis) * a + c for a, c in zip(axis, cross(v, axis)))


@cache
def destinations(move):
    """destinations(move)[i] is where the sticker at i ends up."""
    axis = GEOMETRY[move[0]][0]
    result = []
    for pos, normal in STICKERS:
        if dot(pos, axis) == 1:
            for _ in range({"": 1, "2": 2, "'": 3}[move[1:]]):
                pos, normal = rotate(pos, axis), rotate(normal, axis)
        result.append(INDEX[pos, normal])
    return result


def turn(state, move):
    result = [""] * 54
    for source, target in enumerate(destinations(move)):
        result[target] = state[source]
    return "".join(result)


def apply(state, moves):
    for move in moves.split() if isinstance(moves, str) else moves:
        state = turn(state, move)
    return state


def scramble(length=25, rng=random):
    moves = []
    while len(moves) < length:
        move = rng.choice(MOVES)
        if not moves or move[0] != moves[-1][0]:
            moves.append(move)
    return moves


def piece(*faces):
    """Sticker indices of the piece touching these faces, in the same order."""
    normals = [GEOMETRY[face][0] for face in faces]
    pos = tuple(map(sum, zip(*normals)))
    return tuple(INDEX[pos, normal] for normal in normals)


@cache
def slots():
    """(edges, corners) as face names. The first face is the orientation reference;
    corners continue in a fixed rotation direction."""
    edges = [a + b for a in "UD" for b in "FRBL"] + ["FR", "FL", "BR", "BL"]
    corners = []
    for a in "UD":
        for b, c in ("FR", "RB", "BL", "LF"):
            na, nb, nc = (GEOMETRY[face][0] for face in (a, b, c))
            corners.append(a + b + c if dot(cross(na, nb), nc) > 0 else a + c + b)
    return edges, corners


def is_odd(permutation):
    return sum(a > b for i, a in enumerate(permutation) for b in permutation[i + 1:]) % 2 == 1


def to_text(state):
    """File format: one line per face, "U RO.GWYB.R"; the letters are FACES, "." is unpainted."""
    return "".join(f"{face} {state[i * 9:i * 9 + 9].replace(' ', '.')}\n" for i, face in enumerate(FACES))


def from_text(text):
    """Read to_text() back. Raises ValueError if this isn't a cube file."""
    lines = text.split("\n")
    state = "".join(line[2:] for line in lines).replace(".", " ")
    if len(state) != 54 or set(state) - set(FACES + " ") or to_text(state) != text \
            or any(state[i * 9 + 4] != face for i, face in enumerate(FACES)):
        raise ValueError("not a cube file")
    return state


def fill(state):
    """Add every color that follows from the stickers painted so far (" " = blank).

    Returns None if no real cube looks like this. Each piece exists only once, so
    a few stickers often decide the others.
    ponytail: ignores flips, twists and swaps; validate() reports those at the end.
    """
    result = list(state)
    for places in slots():
        # Ways to put a piece in each place: (piece, its colors as placed there).
        options = {
            place: [(name, name[n:] + name[:n]) for name in places for n in range(len(name))
                    if all(state[i] in (" ", c) for i, c in zip(piece(*place), name[n:] + name[:n]))]
            for place in places
        }
        before = None
        while before != (before := sum(map(len, options.values()))):
            for place in places:
                names = {name for name, _ in options[place]}
                if len(names) == 1:  # this piece is taken, so it can't be anywhere else
                    for other in places:
                        if other != place:
                            options[other] = [o for o in options[other] if o[0] not in names]
            for name in places:
                homes = [place for place in places if any(o[0] == name for o in options[place])]
                if not homes:
                    return None
                if len(homes) == 1:  # the only place left for this piece
                    options[homes[0]] = [o for o in options[homes[0]] if o[0] == name]
        for place, ways in options.items():
            if not ways:
                return None
            for i, colors in zip(piece(*place), zip(*(way for _, way in ways))):
                if len(set(colors)) == 1:
                    result[i] = colors[0]
    if any(result.count(face) > 9 for face in FACES):
        return None
    return "".join(result)


def validate(state):
    """Return a list of problems; an empty list means the cube can be solved."""
    return [message for message, _ in problems(state)]


def problems(state):
    """Like validate, with each problem's sticker indices; empty when the problem has no one place."""
    blank = sum(sticker not in FACES for sticker in state)
    if blank or len(state) != 54:
        return [(f"Stickers that still need a color: {blank or 54 - len(state)}.", ())]
    if any(state[i * 9 + 4] != face for i, face in enumerate(FACES)):
        return [("The center colors must not change.", ())]
    counts = Counter(state)
    errors = [(f"There are {counts[f]} {COLORS[f]} stickers; there must be 9.", ()) for f in FACES if counts[f] != 9]
    if errors:
        return errors

    permutations, orientations = [], []
    for places in slots():
        found, total = [], 0
        for place in places:
            stickers = piece(*place)
            colors = "".join(state[i] for i in stickers)
            # Rotate the colors until they spell a real piece; the amount is its flip/twist.
            for amount in range(len(colors)):
                name = colors[amount:] + colors[:amount]
                if name in places:
                    found.append((name, stickers))
                    total += amount
                    break
            else:
                errors.append((f"No real piece has these colors: {', '.join(COLORS[c] for c in colors)}.", stickers))
        names = Counter(name for name, _ in found)
        errors += [(f"This piece appears {n} times: {', '.join(COLORS[c] for c in name)}.",
                    tuple(i for other, stickers in found if other == name for i in stickers))
                   for name, n in names.items() if n > 1]
        permutations.append([places.index(name) for name, _ in found])
        orientations.append(total)
    if errors:
        return errors

    if orientations[0] % 2:
        errors.append(("An edge piece is flipped. Check the two-color pieces.", ()))
    if orientations[1] % 3:
        errors.append(("A corner piece is twisted. Check the three-color pieces.", ()))
    if is_odd(permutations[0]) != is_odd(permutations[1]):
        errors.append(("Two pieces are swapped. Check that every face was painted the right way round.", ()))
    return errors

    permutations, orientations = [], []
    for places in slots():
        found, total = [], 0
        for place in places:
            colors = "".join(state[i] for i in piece(*place))
            # Rotate the colors until they spell a real piece; the amount is its flip/twist.
            for amount in range(len(colors)):
                name = colors[amount:] + colors[:amount]
                if name in places:
                    found.append(name)
                    total += amount
                    break
            else:
                errors.append(f"No real piece has these colors: {', '.join(COLORS[c] for c in colors)}.")
        errors += [f"This piece appears {n} times: {', '.join(COLORS[c] for c in name)}."
                   for name, n in Counter(found).items() if n > 1]
        permutations.append([places.index(name) for name in found])
        orientations.append(total)
    if errors:
        return errors

    if orientations[0] % 2:
        errors.append("An edge piece is flipped. Check the two-color pieces.")
    if orientations[1] % 3:
        errors.append("A corner piece is twisted. Check the three-color pieces.")
    if is_odd(permutations[0]) != is_odd(permutations[1]):
        errors.append("Two pieces are swapped. Check that every face was painted the right way round.")
    return errors
