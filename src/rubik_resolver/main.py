"""3D Rubik's cube. Run with: uv run rubik-resolver"""
import subprocess
import sys
from collections import deque
from itertools import pairwise
from math import cos, pi, sin
from pathlib import Path
from textwrap import fill as wrap

from panda3d.core import loadPrcFileData
from ursina import (
    Button, EditorCamera, Entity, Mesh, Slider, Text, Texture, Ursina, Vec3, camera, color, held_keys, mouse, time,
    window,
)
from ursina.shaders.text_shader import text_shader
from ursina.shaders.unlit_shader import unlit_shader
from ursina.shaders.unlit_with_fog_shader import unlit_with_fog_shader

from rubik_resolver.cube import (
    COLORS, FACES, GEOMETRY, SOLVED, STICKERS, apply, fill, from_text, problems, scramble, to_text, turn,
    validate,
)
from rubik_resolver.solver import Step, solve, tracks

PAINT = {
    "yellow": color.hex("#ffd500"), "white": color.hex("#f5f5f5"), "green": color.hex("#009b48"),
    "blue": color.hex("#0046ad"), "orange": color.hex("#ff6a00"), "red": color.hex("#c41e3a"),
}
UNPAINTED = color.hex("#5a6270")
HOW_TO = ("Hold your cube with yellow on top and green in front, then copy its colors here.\n"
          "Pick a color and click or drag over the stickers: each color stays at 9, the sticker you cover moves over.")
# Runs as its own program: on macOS, tkinter and the 3D window can't share one.
FILE_DIALOG = """
import sys, tkinter
from tkinter import filedialog
root = tkinter.Tk()
root.withdraw()
root.attributes("-topmost", True)
root.update()
options = {"filetypes": [("Cube", "*.txt")]}
if sys.argv[1] == "Save":
    print(filedialog.asksaveasfilename(defaultextension=".txt", initialfile="cube.txt", **options))
else:
    print(filedialog.askopenfilename(**options))
"""
# Unfolded cube: a cross with one side face in the middle, the other sides in a row and top/bottom above/below.
LABELS = {"U": "Top", "L": "Left", "F": "Front", "R": "Right", "B": "Back", "D": "Bottom"}
SIDES = "FRBL"  # around the cube: each face's right-hand neighbour comes next
NET_LEFT, NET_TOP, NET_CELL = -0.79, 0.27, 0.054
NET_GAP = 0.012  # between faces of the unfolded cube, so each face's border stands apart
NET_BORDER = 0.004  # width of the light frame around each face
# Camera angles (pitch, yaw) that look at a corner of the cube, and the three faces each one shows.
VIEWS = {(pitch, yaw): top + sides for top, pitch in (("U", 28), ("D", -28))
         for sides, yaw in (("FR", -35), ("RB", -125), ("BL", 145), ("LF", 55))}
SCRAMBLE_SECONDS = 0.08  # per turn, at speed 1
SOLVE_SECONDS = 0.35
SPEEDS = [0.05, 0.1, 0.25, 0.5, 1, 2, 4]  # the stops of the slider
WINDOW_SIZE = (1280, 750)
LOGO = Path(__file__).with_name("logo.png")  # made from logo.svg: rsvg-convert -w 256 -h 256 logo.svg -o logo.png
TABS = ("Constructor", "Resolver")
TAB_COLORS = {True: color.azure, False: color.dark_gray}  # by whether the tab is open
RESOLVER_HINT = "Press Solve to play the solution. Each move comes with the reason for it."
PIECE_SIZE = 0.98
STICKER_SIZE = 0.86
# Characters inside a unit square, as lines through (x, y) points.
GLYPHS = {
    "X": [[(-0.32, -0.32), (0.32, 0.32)], [(-0.32, 0.32), (0.32, -0.32)]],
    "A": [[(-0.3, -0.36), (0, 0.36), (0.3, -0.36)], [(-0.16, -0.06), (0.16, -0.06)]],
    "B": [[(-0.28, -0.36), (-0.28, 0.36), (0.12, 0.36), (0.24, 0.25), (0.24, 0.11), (0.12, 0), (-0.28, 0)],
          [(0.12, 0), (0.28, -0.12), (0.28, -0.25), (0.14, -0.36), (-0.28, -0.36)]],
    "C": [[(0.28, 0.26), (0.12, 0.36), (-0.12, 0.36), (-0.28, 0.2), (-0.28, -0.2), (-0.12, -0.36), (0.12, -0.36),
           (0.28, -0.26)]],
    "D": [[(-0.28, 0.36), (0.08, 0.36), (0.28, 0.16), (0.28, -0.16), (0.08, -0.36), (-0.28, -0.36), (-0.28, 0.36)]],
    "E": [[(0.26, 0.36), (-0.26, 0.36), (-0.26, -0.36), (0.26, -0.36)], [(-0.26, 0), (0.18, 0)]],
    "F": [[(0.26, 0.36), (-0.26, 0.36), (-0.26, -0.36)], [(-0.26, 0), (0.18, 0)]],
    "G": [[(0.28, 0.26), (0.12, 0.36), (-0.12, 0.36), (-0.28, 0.2), (-0.28, -0.2), (-0.12, -0.36), (0.12, -0.36),
           (0.28, -0.22), (0.28, -0.02), (0.04, -0.02)]],
    "H": [[(-0.26, 0.36), (-0.26, -0.36)], [(0.26, 0.36), (0.26, -0.36)], [(-0.26, 0), (0.26, 0)]],
    "I": [[(0, 0.36), (0, -0.36)], [(-0.18, 0.36), (0.18, 0.36)], [(-0.18, -0.36), (0.18, -0.36)]],
    "J": [[(-0.06, 0.36), (0.26, 0.36)], [(0.14, 0.36), (0.14, -0.2), (0, -0.36), (-0.14, -0.36), (-0.26, -0.22)]],
    "K": [[(-0.26, 0.36), (-0.26, -0.36)], [(0.26, 0.36), (-0.26, -0.04)], [(-0.1, 0.06), (0.28, -0.36)]],
    "L": [[(-0.24, 0.36), (-0.24, -0.36), (0.26, -0.36)]],
    "1": [[(-0.14, 0.22), (0.04, 0.36), (0.04, -0.36)], [(-0.16, -0.36), (0.22, -0.36)]],
    "2": [[(-0.26, 0.22), (-0.12, 0.36), (0.12, 0.36), (0.26, 0.22), (0.26, 0.08), (-0.26, -0.36), (0.28, -0.36)]],
}
# A letter per path a sticker of a moving piece takes, 1 where it is now and 2 where it goes: A1 -> A2, B1 -> B2, ...
PATH_NAMES = "ABCDEFGHIJKL"  # at most four corners, three stickers each, move together
MARK_NAMES = [name + digit for name in PATH_NAMES for digit in "12"]
# Each path has its own color, none of them a sticker color; after six they start over.
PATH_COLORS = ("#00e5ff", "#ff2bd6", "#b6ff00", "#a070ff", "#8b5a2b", "#00ffa0")
MARK_COLORS = {name: color.hex(PATH_COLORS[k % len(PATH_COLORS)]) for k, name in enumerate(PATH_NAMES)}
STROKE = 0.06  # half the width
DOT_ANGLES = [k * pi / 6 for k in range(12)]
OUTLINE = 0.1  # half the width of the black line around a colored mark, so it shows on any sticker
# Turns a letter to read upright on each face, the same way up as on the unfolded cube.
FACE_ROTATION = {"F": (0, 0, 0), "R": (0, -90, 0), "B": (0, 180, 0), "L": (0, 90, 0), "U": (90, 0, 0), "D": (-90, 0, 0)}

# macOS draws everything black unless we ask for modern OpenGL before the window
# opens, and that in turn rejects "version 130" shaders. Letters also come out as
# solid blocks there unless their unused outline is made transparent.
if sys.platform == "darwin":
    loadPrcFileData("", "gl-version 3 2")
    text_shader.default_input["outline_color"] = color.clear
    for shader in (text_shader, unlit_shader, unlit_with_fog_shader):
        shader.vertex = shader.vertex.replace("#version 130", "#version 150")
        shader.compile()


def net_layout(center):
    """Face -> (column, row) of its top left corner on the unfolded cube, and the quarter turns clockwise
    its stickers make, when the side face `center` sits in the middle of the cross."""
    k = SIDES.index(center)
    layout = {SIDES[(k + n - 1) % 4]: (3 * n, 3, 0) for n in range(4)}
    # Top and bottom turn with the middle face so their edge next to it still touches it.
    layout["U"], layout["D"] = (3, 0, k), (3, 6, -k)
    return layout


def turned(row, col, quarters):
    """A sticker's (row, col) after its 3x3 face turns this many quarters clockwise."""
    for _ in range(quarters % 4):
        row, col = col, 2 - row
    return row, col


def paint_of(face):
    return PAINT[COLORS[face]] if face in COLORS else UNPAINTED


def to_scene(v):
    """Ursina's z axis points into the screen; the model's points at the viewer."""
    return Vec3(v[0], v[1], -v[2])


def letter_mesh(text, stroke=STROKE):
    """The characters of `text` side by side, together filling a unit square."""
    vertices, triangles = [], []
    size = 1 if len(text) == 1 else 0.6
    for k, char in enumerate(text):
        shift = (k - (len(text) - 1) / 2) * 0.5
        for line in GLYPHS[char]:
            points = [(x * size + shift, y * size) for x, y in line]
            for (x1, y1), (x2, y2) in pairwise(points):
                length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
                ux, uy = (x2 - x1) / length * stroke, (y2 - y1) / length * stroke
                n = len(vertices)
                vertices += [(x1 + uy, y1 - ux, 0), (x1 - uy, y1 + ux, 0), (x2 - uy, y2 + ux, 0), (x2 + uy, y2 - ux, 0)]
                triangles += [n, n + 1, n + 2, n, n + 2, n + 3]
            for x, y in points:  # a round dot on every point closes the corners without poking out
                n = len(vertices)
                vertices += [(x + stroke * cos(a), y + stroke * sin(a), 0) for a in DOT_ANGLES]
                triangles += [i for k in range(1, len(DOT_ANGLES) - 1) for i in (n, n + k, n + k + 1)]
    return Mesh(vertices=vertices, triangles=triangles)


class CubeView(Entity):
    """Draws the cube and plays queued turns.

    The parts never change owner: after each turn they go back to where they
    started and are repainted from the model, so rounding errors can't build up.
    """

    def __init__(self, state=SOLVED, on_change=None):
        super().__init__()
        self.state = state
        self.queue = deque()  # (Step, seconds)
        self.history = []  # turns already played, for stepping back
        self.undoing = False
        self.paused = False
        self.current = None
        self.progress = 0
        self.speed = 1
        self.on_change = on_change or (lambda: None)
        self.pivot = Entity()
        positions = sorted({pos for pos, _ in STICKERS})
        self.parts = [
            (pos, Entity(model="cube", color=color.black, position=to_scene(pos), scale=PIECE_SIZE))
            for pos in positions
        ]
        self.stickers = []
        self.cells = []  # the same stickers on the unfolded cube, once there is one
        # A1 marks a sticker to move and A2 where it goes; on the 3D cube and on the unfolded one.
        self.marks = {(name, flat): [Entity(model=letter_mesh(name), double_sided=True, enabled=False)]
                      for name in MARK_NAMES for flat in (False, True)}
        for (name, _), marks in self.marks.items():
            for mark in marks:  # same plane as the mark: drawn first and left out of the depth buffer, so the mark covers it
                mark.setBin("fixed", 1)
                outline = Entity(parent=mark, model=letter_mesh(name, OUTLINE), color=color.black, double_sided=True)
                outline.setBin("fixed", 0)
                outline.setDepthWrite(False)
        for pos, normal in STICKERS:
            sticker = Entity(
                model="cube",
                position=to_scene(pos) + to_scene(normal) * 0.5,
                scale=Vec3(*(0.03 if n else STICKER_SIZE for n in normal)),
            )
            self.stickers.append(sticker)
            self.parts.append((pos, sticker))
        self.repaint()

    def repaint(self):
        for entities in (self.stickers, self.cells):
            for entity, face in zip(entities, self.state):
                entity.color = paint_of(face)
        self.mark_targets()

    def upcoming(self):
        """The turn being played, or else the next one."""
        return self.current or (self.queue[0] if self.queue else None)

    def marked(self):
        """Mark name (A1, A2, B1, ...) -> its sticker, as a 1-tuple, for the upcoming turn."""
        entry = self.upcoming()
        targets, landings = (entry[0].targets, entry[0].landings) if entry else ((), ())
        return {name + digit: (i,) for name, *ends in zip(PATH_NAMES, tracks(self.state, targets), landings)
                for digit, i in zip("12", ends)}

    def mark_targets(self):
        stickers = self.marked()
        ends = {digit: {i for name, places in stickers.items() if name[1] == digit for i in places} for digit in "12"}
        for (name, flat), marks in self.marks.items():
            for mark in marks:
                mark.enabled = False
            if flat and not self.cells:
                continue
            for mark, i in zip(marks, stickers.get(name, ())):
                self.put_mark(mark, name, flat, i, shared=i in ends["1"] and i in ends["2"])

    def put_mark(self, mark, letter, flat, i, shared):
        pos, normal = STICKERS[i]
        if flat:
            mark.parent, right, down, out = self.cells[i], Vec3(1, 0, 0), Vec3(0, -1, 0), Vec3(0, 0, -1)
            mark.position, mark.rotation, size = out, Vec3(0, 0, 0), 1
        else:
            out, right, down = (to_scene(v) for v in GEOMETRY[FACES[i // 9]])
            # A1 rides on its piece; A2 stays where it is while faces turn.
            turning = letter.endswith("1") and self.current and self.stickers[i].parent == self.pivot
            mark.parent = self.pivot if turning else self.parent
            size = STICKER_SIZE
            mark.position = to_scene(pos) + out * 0.53
            mark.rotation = Vec3(*FACE_ROTATION[FACES[i // 9]])
        if shared:  # an origin and a goal on one sticker: origin at the top left, goal at the bottom right
            side = 1 if letter.endswith("2") else -1
            mark.position += (right + down) * 0.22 * size * side
            size *= 0.55
        mark.scale = size
        mark.color = MARK_COLORS.get(letter[0]) or (color.black if self.state[i] in "UDR" else color.white)
        mark.enabled = True

    def final_state(self):
        """The state once every queued turn has been played."""
        pending = [self.current] if self.current else []
        return apply(self.state, [step.move for step, _ in [*pending, *self.queue]])

    def set_state(self, state):
        """Stop playing and show this state."""
        self.queue.clear()
        if self.current:
            self.finish_turn()
        self.history.clear()
        self.paused = False
        self.state = state
        self.repaint()

    def play(self, moves, seconds, label):
        self.paused = False
        self.queue.extend((Step(move, label), seconds) for move in moves)

    def toggle_pause(self):
        self.paused = not self.paused and bool(self.queue)
        self.on_change()

    def step_forward(self):
        """Play one turn, then wait."""
        if self.current:
            self.finish_turn()
        self.paused = bool(self.queue)
        if self.queue:
            self.start_turn()

    def step_back(self):
        """Undo the last turn, then wait with it next in line again."""
        if self.current:
            self.finish_turn()
        if self.history:
            entry = self.history.pop()
            step, seconds = entry
            opposite = step.move[0] + {"": "'", "'": "", "2": "2"}[step.move[1:]]
            self.queue.extendleft([entry, (step._replace(move=opposite, stage="Going back", why=""), seconds)])
            self.paused = self.undoing = True
            self.start_turn()

    def start_turn(self):
        self.current = self.queue.popleft()
        self.progress = 0
        move = self.current[0].move
        axis = GEOMETRY[move[0]][0]
        for pos, part in self.parts:
            if sum(p * a for p, a in zip(pos, axis)) == 1:
                part.parent = self.pivot
        self.mark_targets()
        self.on_change()

    def pose(self, fraction):
        """Show the current turn part way through (0 to 1)."""
        move = self.current[0].move
        x, y, z = GEOMETRY[move[0]][0]
        angle = {"": 90, "2": 180, "'": -90}[move[1:]] * fraction
        self.pivot.rotation = Vec3(x, y, z) * angle

    def finish_turn(self):
        self.pivot.rotation = Vec3(0, 0, 0)
        for _, part in self.parts:
            part.parent = self.parent
        self.state = turn(self.state, self.current[0].move)
        if not self.undoing:
            self.history.append(self.current)
        self.current = None
        self.undoing = False
        self.repaint()

    def update(self):
        if not self.current:
            if self.paused or not self.queue:
                return
            self.start_turn()
        self.progress += time.dt * self.speed / self.current[1]
        if self.progress >= 1:
            self.finish_turn()
            if self.paused or not self.queue:
                self.paused = bool(self.queue)
                self.on_change()
        else:
            self.pose(self.progress ** 2 * (3 - 2 * self.progress))


class Controls(Entity):
    """The unfolded cube and the 3D one, with two tabs of controls: one to build the cube, one to solve it."""

    def __init__(self):
        super().__init__()
        self.pages = {tab: [] for tab in TABS}
        build, resolve = (self.pages[tab] for tab in TABS)
        self.tab_buttons = {tab: Button(text=tab, parent=camera.ui, scale=(0.17, 0.045),
                                        position=(NET_LEFT + 0.085 + n * 0.18, 0.47),
                                        on_click=lambda tab=tab: self.show_tab(tab))
                            for n, tab in enumerate(TABS)}
        self.tab = TABS[0]
        self.status = Text(origin=(0, 0), y=0.42, scale=1.5)
        self.view = CubeView(on_change=self.show_turn)
        self.brush = "U"

        self.why = Text(position=(NET_LEFT, 0.385))
        # Per face: a light border around a black backing, and the face's name on its center.
        self.frames = {face: (Entity(parent=camera.ui, model="quad", scale=3 * NET_CELL + 2 * NET_BORDER,
                                     color=color.light_gray),
                              Entity(parent=camera.ui, model="quad", scale=3 * NET_CELL, color=color.black),
                              Text(text=LABELS[face], origin=(0, 0), scale=0.58,
                                   color=color.black if face in "UD" else color.white))
                       for face in FACES}
        self.view.cells += [Entity(parent=camera.ui, model="quad", collider="box", scale=NET_CELL * 0.92)
                            for _ in range(54)]
        self.arrange("F")
        for column, text, step in ((0.75, "<", -1), (2.25, ">", 1)):  # move the middle of the cross left / right
            button = Button(text=" ", parent=camera.ui, scale=(0.07, 0.06),
                            position=(NET_LEFT + column * NET_CELL, NET_TOP - 8 * NET_CELL),
                            on_click=lambda step=step: self.arrange(SIDES[(SIDES.index(self.center) + step) % 4]))
            button.text_entity.use_tags = False  # with tags on, "<" starts a color tag
            button.text = text
            build.append(button)

        self.palette = {}
        for n, face in enumerate(FACES):
            self.palette[face] = button = Button(
                text="0/9", parent=camera.ui, color=paint_of(face), highlight_color=paint_of(face),
                text_color=color.black if face in "UD" else color.white,
                position=(NET_LEFT + (n + 0.5) * 12 / 7 * NET_CELL, -0.29), scale=(0.08, 0.05),
                on_click=lambda face=face: self.pick(face))
            build.append(button)
        for n, (page, text, action) in enumerate((
            (build, "Reset", lambda: self.load(SOLVED, "Solved cube")),
            (build, "Scramble", self.scramble),
            (build, "Check", self.check),
        )):
            page.append(Button(text=text, parent=camera.ui, position=(NET_LEFT + (3 * n + 1.5) * NET_CELL, -0.38),
                               scale=(0.15, 0.06), on_click=action))
        self.verdict = Text(position=(NET_LEFT + 9.2 * NET_CELL, -0.38), origin=(-0.5, 0))
        build.append(self.verdict)
        resolve.append(Button(text="Solve", parent=camera.ui, position=(NET_LEFT + 1.5 * NET_CELL, -0.38),
                              scale=(0.15, 0.06), on_click=self.solve))
        for column, text, action in ((8, "Save", self.save), (11, "Open", self.open)):
            build.append(Button(text=text, parent=camera.ui, scale=(0.15, 0.06), on_click=action,
                                position=(NET_LEFT + column * NET_CELL, NET_TOP - 8 * NET_CELL)))
        for x, text, action in ((0.27, "Back", self.view.step_back), (0.44, "Pause", self.view.toggle_pause),
                                (0.61, "Next", self.view.step_forward)):
            button = Button(text=text, parent=camera.ui, position=(x, -0.345), scale=(0.15, 0.05), on_click=action)
            resolve.append(button)
            if text == "Pause":
                self.pause = button
        for y, digit in ((-0.345, "1"), (-0.403, "2")):
            resolve.append(Button(text=f"Go to {digit}", parent=camera.ui, position=(0, y), scale=(0.15, 0.05),
                                  on_click=lambda digit=digit: self.go_to(digit)))
        self.speed_text = Text(position=(0.735, -0.405))
        self.speed = Slider(0, len(SPEEDS) - 1, default=SPEEDS.index(1), step=1, dynamic=True, text="Speed",
                            position=(0.19, -0.415), on_value_changed=self.change_speed)
        self.speed.knob.text_entity.enabled = False  # it would show the stop's number, not the speed
        self.change_speed()
        resolve += [self.speed_text, self.speed]
        resolve.append(Text(text="Keys: U D L R F B turn a face (Shift: other way), Space pauses, "
                  "arrows step.  Drag the cube to look around, scroll to zoom.\n"
                  "A1, B1...: the pieces to move.  A2, B2...: where they go.  Keys 1 and 2 turn the camera to them.",
             origin=(0, 0), y=-0.46, scale=0.8))

        self.orbit = EditorCamera(rotate_key="left mouse", pan_speed=(0, 0))
        self.orbit.rotation = Vec3(28, -35, 0)
        self.look = None  # (pitch, yaw) the camera is moving to
        self.chosen = []  # stickers the person painted, oldest first; others move first in a swap
        self.check_marks = []  # X on the stickers Check found wrong, flat and 3D; grows as needed
        self.initial = None  # the cube as it was when Solve was pressed
        self.dialog = None  # (file dialog process, what to do with the chosen path)
        self.pick("U")
        self.show_tab(TABS[0])
        self.load(SOLVED, "Paint your cube or press Scramble, then open Resolver")

    def arrange(self, center):
        """Lay out the unfolded cube with this side face in the middle of the cross."""
        self.center = center
        for face, (net_col, net_row, quarters) in net_layout(center).items():
            left = NET_LEFT + net_col * NET_CELL + net_col // 3 * NET_GAP
            top = NET_TOP - net_row * NET_CELL - net_row // 3 * NET_GAP
            middle = (left + 1.5 * NET_CELL, top - 1.5 * NET_CELL)
            for entity, z in zip(self.frames[face], (2, 1, -1)):
                entity.position = (*middle, z)
            for n in range(9):
                row, col = turned(n // 3, n % 3, quarters)
                self.view.cells[FACES.index(face) * 9 + n].position = (left + (col + 0.5) * NET_CELL,
                                                                       top - (row + 0.5) * NET_CELL)

    def show_tab(self, tab):
        self.tab = tab
        self.forget_check()
        if tab == TABS[0]:  # the solution only plays in the Resolver; it waits there, paused, until Play
            self.view.paused = bool(self.view.queue)
        for name, entities in self.pages.items():
            for entity in entities:
                entity.enabled = name == tab
        for name, button in self.tab_buttons.items():
            button.color = button.highlight_color = TAB_COLORS[name == tab]
        self.show_turn()

    def show_turn(self):
        """Show the turn being played or, while paused, the one that comes next."""
        view = self.view
        self.pause.text = "Play" if view.paused else "Pause"
        entry = view.upcoming()
        if entry:
            step = entry[0]
            self.status.text = f"{step.stage}: {step.move}" if view.current else f"Next: {step.move}   ({step.stage})"
            self.why.text = wrap(step.why, 105)
        else:
            self.status.text = "Solved" if view.state == SOLVED else "Ready to solve"
            self.why.text = HOW_TO if self.tab == TABS[0] else RESOLVER_HINT

    def change_speed(self):
        self.view.speed = SPEEDS[self.speed.value]
        self.speed_text.text = f"{self.view.speed}x"

    def turn_left(self, view):
        """How far (pitch, yaw) the camera still has to turn to this view, the short way round."""
        pitch, yaw = view
        return pitch - self.orbit.rotation_x, (yaw - self.orbit.rotation_y + 180) % 360 - 180

    def go_to(self, digit):
        """Turn the camera to where most stickers marked with this digit (1: origins, 2: goals) show."""
        faces = [FACES[i // 9] for name, places in self.view.marked().items() if name[1] == digit for i in places]
        if not faces:
            self.status.text = f"Press Solve first: then A{digit} marks a piece"
            return
        # Between equally good views, take the one that needs the least turning.
        self.look = max(VIEWS, key=lambda view: (sum(face in VIEWS[view] for face in faces),
                                                 -sum(map(abs, self.turn_left(view)))))

    def move_camera(self):
        if self.look:
            pitch, yaw = self.turn_left(self.look)
            if abs(pitch) + abs(yaw) < 0.5:
                self.look = None
            else:
                part = min(1, time.dt * 8)
                self.orbit.rotation = Vec3(self.orbit.rotation_x + pitch * part, self.orbit.rotation_y + yaw * part, 0)

    def pick(self, face):
        self.brush = face
        for other, button in self.palette.items():
            button.scale = (0.092, 0.075) if other == face else (0.08, 0.05)

    def load(self, state, message):
        self.chosen = []
        self.show_cube(state, message)

    def check(self):
        """Say whether the cube could be a real one, and if not, why."""
        self.forget_check()
        found = problems(self.view.final_state())
        errors = [message for message, _ in found]
        self.verdict.color = color.red if errors else color.lime
        self.verdict.text = wrap("\n".join(errors[:2]), 40) if errors else "Real cube: open Resolver and press Solve"
        wrong = sorted({i for _, stickers in found for i in stickers})
        while len(self.check_marks) < 2 * len(wrong):
            self.check_marks.append(Entity(model=letter_mesh("X"), double_sided=True))
        for mark, (i, flat) in zip(self.check_marks, ((i, flat) for i in wrong for flat in (True, False))):
            self.view.put_mark(mark, "X", flat, i, shared=False)

    def forget_check(self):
        """The cube changed or is out of sight, so the last check no longer applies."""
        self.verdict.text = ""
        for mark in self.check_marks:
            mark.enabled = False

    def show_cube(self, state, message):
        self.forget_check()
        self.initial = None
        self.view.set_state(state)
        self.show_turn()
        self.status.text = message
        for face in FACES:
            button, count = self.palette[face], state.count(face)
            button.text = f"{count}/9"

    def paint(self, i):
        """Give sticker i the brush color. Each color stays at 9: a sticker of the brush color
        takes the color that was covered, so painting yellow white turns a white sticker yellow."""
        view = self.view
        if i % 9 == 4:
            self.status.text = "The centers are fixed: they show how to hold the cube"
            return
        if view.current or view.queue:
            self.status.text = "Wait for the cube to stop turning"
            return
        state, brush = list(view.state), self.brush
        if state[i] == brush:  # already right: keep it from moving in later swaps
            self.chosen = [j for j in self.chosen if j != i] + [i]
            return
        if state.count(brush) >= 9:
            # Prefer a sticker not painted by hand, then one on a face not painted on yet (so swaps don't
            # undo faces already copied), then one pushed off its own face by an earlier swap,
            # then the same spot on its own face.
            touched = {k // 9 for k in self.chosen} | {i // 9}
            j = min((j for j, face in enumerate(state) if face == brush and j % 9 != 4),
                    key=lambda j: (j in self.chosen, j // 9 in touched, FACES[j // 9] == brush, j % 9 != i % 9,
                                   self.chosen.index(j) if j in self.chosen else 0))
            state[j] = state[i]
            if j in self.chosen:
                self.chosen.remove(j)
        state[i] = brush
        self.chosen = [j for j in self.chosen if j != i] + [i]
        self.show_cube("".join(state), "Press Check when the cube matches yours")

    def scramble(self):
        # An unfinished or impossible cube can't be scrambled into a solvable one.
        start = SOLVED if validate(self.view.state) else self.view.state
        self.load(start, "")
        self.view.play(scramble(), SCRAMBLE_SECONDS, "Scrambling")

    def solve(self):
        state = self.view.final_state()
        errors = validate(state)
        if errors:
            self.status.text = "\n".join(errors[:2])
            return
        if state == SOLVED and not self.view.queue:
            self.status.text = "Already solved"
            return
        if state != SOLVED:  # otherwise this only resumes a paused solution
            self.initial = state
        self.view.queue.extend((step, SOLVE_SECONDS) for step in solve(state))
        self.view.paused = False
        self.view.mark_targets()
        self.show_turn()

    def ask_path(self, kind, action):
        """Show a file dialog without freezing the cube; update() picks up the answer."""
        if not self.dialog:
            process = subprocess.Popen([sys.executable, "-X", "utf8", "-c", FILE_DIALOG, kind],
                                       stdout=subprocess.PIPE, encoding="utf-8")
            self.dialog = process, action

    def check_dialog(self):
        if self.dialog and self.dialog[0].poll() is not None:
            (process, action), self.dialog = self.dialog, None
            path = process.stdout.read().rstrip("\n")
            if process.returncode:
                self.status.text = "The file window could not be opened"
            elif path:  # empty when cancelled
                action(Path(path))

    def saveable(self):
        """The starting cube, even while its solution plays."""
        return self.initial or self.view.final_state()

    def save(self):
        state = self.saveable()
        self.ask_path("Save", lambda path: self.save_to(path, state))

    def save_to(self, path, state):
        try:
            path.write_text(to_text(state), encoding="utf-8")
            self.status.text = f"Saved {path.name}"
        except OSError as error:
            self.status.text = f"Could not save: {error.strerror}"

    def open(self):
        self.ask_path("Open", self.open_from)

    def open_from(self, path):
        try:
            state = from_text(path.read_text(encoding="utf-8"))
        except OSError as error:
            self.status.text = f"Could not open: {error.strerror}"
            return
        except ValueError:
            self.status.text = f"{path.name} is not a cube file"
            return
        # A half-painted cube opens as it was saved; old files with blank stickers get what follows.
        self.load(fill(state) or state, f"Opened {path.name}")

    def input(self, key):
        if key == "left mouse down":
            # Dragging over the form paints; dragging anywhere else orbits.
            self.orbit.rotate_key = "nothing" if mouse.hovered_entity else "left mouse"
            if not mouse.hovered_entity:
                self.look = None  # dragging takes over from an automatic camera move
        elif key in ("1", "2"):
            self.go_to(key)
        elif key == "space":
            self.view.toggle_pause()
        elif key == "right arrow":
            self.view.step_forward()
        elif key == "left arrow":
            self.view.step_back()
        elif key.upper() in FACES and not (self.view.paused and self.view.queue):
            self.initial = None
            self.forget_check()
            self.view.play([key.upper() + ("'" if held_keys["shift"] else "")], SOLVE_SECONDS, "Turning")

    def update(self):
        self.check_dialog()
        self.move_camera()
        if mouse.left and mouse.hovered_entity in self.view.cells and self.tab == TABS[0]:
            self.paint(self.view.cells.index(mouse.hovered_entity))


def build():
    camera.overlay.enabled = False  # for fades; still has the unpatched shader
    # Ursina leaves the UI layer unsized when the window size is given up front.
    camera.ui_lens.set_film_size(20 * window.aspect_ratio, 20)
    window.color = color.hex("#20242c")
    camera.position = (0, 0, -18)
    # Crop the logo's rounded corners: their transparency comes out black here, and the tile matches the window anyway.
    Entity(parent=camera.ui, model="quad", texture=Texture(LOGO), texture_scale=(0.8, 0.8), texture_offset=(0.1, 0.1),
           scale=0.07, position=(0.8, 0.45))
    # Slide the picture sideways so the cube sits to the right of the form.
    camera.perspective_lens.set_film_offset(-0.25 * camera.perspective_lens.get_film_size()[0], 0)
    return Controls()


def run():
    app = Ursina(title="Rubik solver", icon=str(LOGO), borderless=False, fullscreen=False, size=WINDOW_SIZE,
                 development_mode=False)
    build()
    app.run()


if __name__ == "__main__":
    run()
