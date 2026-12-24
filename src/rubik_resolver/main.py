"""3D Rubik's cube. Run with: uv run rubik-resolver"""
import subprocess
import sys
from collections import deque
from pathlib import Path
from textwrap import fill as wrap

from panda3d.core import loadPrcFileData
from ursina import (
    Button, EditorCamera, Entity, Mesh, Slider, Text, Ursina, Vec3, camera, color, held_keys, lerp, mouse, time, window,
)
from ursina.shaders.text_shader import text_shader
from ursina.shaders.unlit_shader import unlit_shader
from ursina.shaders.unlit_with_fog_shader import unlit_with_fog_shader

from rubik_resolver.cube import COLORS, FACES, GEOMETRY, SOLVED, STICKERS, apply, fill, from_text, piece, scramble, to_text, turn, validate
from rubik_resolver.solver import Step, find, solve

PAINT = {
    "yellow": color.hex("#ffd500"), "white": color.hex("#f5f5f5"), "green": color.hex("#009b48"),
    "blue": color.hex("#0046ad"), "orange": color.hex("#ff6a00"), "red": color.hex("#c41e3a"),
}
UNPAINTED = color.hex("#5a6270")
HOW_TO = ("Hold your cube with yellow on top and green in front, then copy its colors here.\n"
          "Pick a color and click or drag over the stickers. Stickers with only one possible color fill in alone.")
ERASER = " "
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
BLANK = "".join(face if i % 9 == 4 else " " for i, face in enumerate(SOLVED))  # centers only
# Unfolded cube: face -> (column, row) of its top left sticker, and its label.
NET = {"U": (3, 0, "Top"), "L": (0, 3, "Left"), "F": (3, 3, "Front"), "R": (6, 3, "Right"),
       "B": (9, 3, "Back"), "D": (3, 6, "Bottom")}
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
TABS = ("Constructor", "Resolver")
TAB_COLORS = {True: color.azure, False: color.dark_gray}  # by whether the tab is open
RESOLVER_HINT = "Press Solve to play the solution. Each move comes with the reason for it."
PIECE_SIZE = 0.98
STICKER_SIZE = 0.86
MAX_MARKS = 12  # stickers of four corners
# Letters inside a unit square, as strokes from (x, y) to (x, y).
LETTERS = {
    "X": [((-0.32, -0.32), (0.32, 0.32)), ((-0.32, 0.32), (0.32, -0.32))],
    "Y": [((-0.3, 0.34), (0, 0)), ((0.3, 0.34), (0, 0)), ((0, 0.04), (0, -0.36))],
}
STROKE = 0.06  # half the width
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


def paint_of(face):
    return PAINT[COLORS[face]] if face in COLORS else UNPAINTED


def to_scene(v):
    """Ursina's z axis points into the screen; the model's points at the viewer."""
    return Vec3(v[0], v[1], -v[2])


def letter_mesh(letter):
    vertices, triangles = [], []
    for (x1, y1), (x2, y2) in LETTERS[letter]:
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        dx, dy = (y1 - y2) / length * STROKE, (x2 - x1) / length * STROKE
        n = len(vertices)
        vertices += [(x1 - dx, y1 - dy, 0), (x1 + dx, y1 + dy, 0), (x2 + dx, y2 + dy, 0), (x2 - dx, y2 - dy, 0)]
        triangles += [n, n + 1, n + 2, n, n + 2, n + 3]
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
        # X marks the pieces to move and Y where they go; on the 3D cube and on the unfolded one.
        self.marks = {(letter, flat): [Entity(model=letter_mesh(letter), double_sided=True, enabled=False)
                                       for _ in range(MAX_MARKS)]
                      for letter in LETTERS for flat in (False, True)}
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
        """The stickers with an X and with a Y for the upcoming turn."""
        entry = self.upcoming()
        targets, goals = (entry[0].targets, entry[0].goals) if entry else ((), ())
        return {letter: [i for place in places for i in piece(*place)]
                for letter, places in (("X", find(self.state, targets)), ("Y", goals))}

    def mark_targets(self):
        stickers = self.marked()
        for (letter, flat), marks in self.marks.items():
            for mark in marks:
                mark.enabled = False
            if flat and not self.cells:
                continue
            for mark, i in zip(marks, stickers[letter]):
                self.put_mark(mark, letter, flat, i, shared=i in stickers["X"] and i in stickers["Y"])

    def put_mark(self, mark, letter, flat, i, shared):
        pos, normal = STICKERS[i]
        if flat:
            mark.parent, right, down, out = self.cells[i], Vec3(1, 0, 0), Vec3(0, -1, 0), Vec3(0, 0, -1)
            mark.position, mark.rotation, size = out, Vec3(0, 0, 0), 1
        else:
            out, right, down = (to_scene(v) for v in GEOMETRY[FACES[i // 9]])
            # The X rides on its piece; the Y stays where it is while faces turn.
            turning = letter == "X" and self.current and self.stickers[i].parent == self.pivot
            mark.parent = self.pivot if turning else self.parent
            size = STICKER_SIZE
            mark.position = to_scene(pos) + out * 0.53
            mark.rotation = Vec3(*FACE_ROTATION[FACES[i // 9]])
        if shared:  # both letters on one sticker: X at the top left, Y at the bottom right
            side = 1 if letter == "Y" else -1
            mark.position += (right + down) * 0.22 * size * side
            size *= 0.55
        mark.scale = size
        mark.color = color.black if self.state[i] in "UDR" else color.white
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
        for i in range(54):
            face, row, col = FACES[i // 9], i % 9 // 3, i % 3
            net_col, net_row, label = NET[face]
            left = NET_LEFT + net_col * NET_CELL + net_col // 3 * NET_GAP
            top = NET_TOP - net_row * NET_CELL - net_row // 3 * NET_GAP
            position = (left + (col + 0.5) * NET_CELL, top - (row + 0.5) * NET_CELL)
            if i % 9 == 0:  # frame the face: a light border around a black backing
                center = (left + 1.5 * NET_CELL, top - 1.5 * NET_CELL)
                for size, paint, z in ((3 * NET_CELL + 2 * NET_BORDER, color.light_gray, 2),
                                       (3 * NET_CELL, color.black, 1)):
                    Entity(parent=camera.ui, model="quad", position=(*center, z), scale=size, color=paint)
            self.view.cells.append(Entity(
                parent=camera.ui, model="quad", collider="box", position=position, scale=NET_CELL * 0.92))
            if i % 9 == 4:
                Text(text=label, position=(*position, -1), origin=(0, 0), scale=0.58,
                     color=color.black if face in "UD" else color.white)

        self.palette = {}
        for n, face in enumerate(FACES + ERASER):
            self.palette[face] = button = Button(
                text="Erase", parent=camera.ui, color=paint_of(face), highlight_color=paint_of(face),
                text_color=color.black if face in "UD" else color.white,
                position=(NET_LEFT + (n + 0.5) * 12 / 7 * NET_CELL, -0.29), scale=(0.08, 0.05),
                on_click=lambda face=face: self.pick(face))
            build.append(button)
        for n, (page, text, action) in enumerate((
            (build, "Clear", lambda: self.load(BLANK, "Paint your cube, then open Resolver")),
            (build, "Reset", lambda: self.load(SOLVED, "Solved cube")),
            (build, "Scramble", self.scramble),
        )):
            page.append(Button(text=text, parent=camera.ui, position=(NET_LEFT + (3 * n + 1.5) * NET_CELL, -0.38),
                               scale=(0.15, 0.06), on_click=action))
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
        for y, letter in ((-0.345, "X"), (-0.403, "Y")):
            resolve.append(Button(text=f"Go to {letter}", parent=camera.ui, position=(0, y), scale=(0.15, 0.05),
                                  on_click=lambda letter=letter: self.go_to(letter)))
        self.speed_text = Text(position=(0.735, -0.405))
        self.speed = Slider(0, len(SPEEDS) - 1, default=SPEEDS.index(1), step=1, dynamic=True, text="Speed",
                            position=(0.19, -0.415), on_value_changed=self.change_speed)
        self.speed.knob.text_entity.enabled = False  # it would show the stop's number, not the speed
        self.change_speed()
        resolve += [self.speed_text, self.speed]
        resolve.append(Text(text="Keys: U D L R F B turn a face (Shift: other way), Space pauses, "
                  "arrows step.  Drag the cube to look around, scroll to zoom.\n"
                  "X: the piece to move.  Y: where it goes.  Keys X and Y turn the camera to them.",
             origin=(0, 0), y=-0.46, scale=0.8))

        self.orbit = EditorCamera(rotate_key="left mouse", pan_speed=(0, 0))
        self.orbit.rotation = Vec3(28, -35, 0)
        self.look = None  # (pitch, yaw) the camera is moving to
        self.painted = None
        self.initial = None  # the cube as it was when Solve was pressed
        self.dialog = None  # (file dialog process, what to do with the chosen path)
        self.pick("U")
        self.show_tab(TABS[0])
        self.load(SOLVED, "Paint your cube or press Scramble, then open Resolver")

    def show_tab(self, tab):
        self.tab = tab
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

    def go_to(self, letter):
        """Turn the camera to where most stickers with this letter show."""
        faces = [FACES[i // 9] for i in self.view.marked()[letter]]
        if not faces:
            self.status.text = f"Press Solve first: then {letter} marks a piece"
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
        if self.view.state.count(face) == 9 and self.painted is not None:
            self.status.text = f"All 9 {COLORS[face]} stickers are used. Erase one to move it."
            return
        self.brush = face
        for other, button in self.palette.items():
            button.scale = (0.092, 0.075) if other == face else (0.08, 0.05)

    def load(self, state, message):
        """Show a cube. Only a cleared one can be painted on."""
        self.painted = state if state == BLANK else None  # what the person chose, without the filled-in part
        self.show_cube(state, message)

    def show_cube(self, state, message):
        self.shown = state
        self.initial = None
        self.view.set_state(state)
        self.show_turn()
        self.status.text = message
        for face in FACES:
            button, count = self.palette[face], state.count(face)
            button.text = f"{count}/9"
            # Fade the colors that are used up.
            used_up = self.painted is not None and count == 9
            button.color = button.highlight_color = lerp(paint_of(face), window.color, 0.7 if used_up else 0)

    def paint(self, i):
        view = self.view
        if i % 9 == 4:
            self.status.text = "The centers are fixed: they show how to hold the cube"
            return
        if view.current or view.queue or self.painted is None or view.state != self.shown:
            if view.current or view.queue or view.state != SOLVED:
                self.status.text = "Press Clear to paint a new cube"
                return
            self.load(BLANK, "")  # a solved cube: nothing to lose, so start painting
        if self.shown[i] == self.brush:
            return
        if self.brush == ERASER and self.painted[i] == ERASER:
            self.status.text = "This one follows from the others. Erase the wrong sticker instead."
            return
        painted = self.painted[:i] + self.brush + self.painted[i + 1:]
        state = fill(painted)
        if state is None:
            fits = [COLORS[face] for face in FACES if fill(self.painted[:i] + face + self.painted[i + 1:])]
            self.status.text = (f"Only {' or '.join(fits)} fits here. If that's wrong, erase the mistake first."
                                if fits else "No color fits here, so another sticker is wrong. Erase it first.")
            return
        self.painted = painted
        if ERASER in state:
            message = f"{state.count(ERASER)} stickers to go"
        else:
            message = "\n".join(validate(state)[:2]) or "Complete! Open Resolver and press Solve"
        self.show_cube(state, message)

    def next_color(self):
        """When a color is used up, move on to one that isn't."""
        if self.painted is not None and self.shown.count(self.brush) == 9:
            left = [face for face in FACES if self.shown.count(face) < 9]
            if left:
                self.pick(left[0])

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
        """The starting cube, even while its solution plays, or a half-painted one."""
        if self.initial:
            return self.initial
        state = self.view.final_state()
        return self.painted if self.painted is not None and state == self.shown else state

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
        filled = fill(state)
        if filled is None:
            self.status.text = f"{path.name} has a cube that can't exist"
            return
        self.load(state, "")
        if ERASER in state:
            self.painted = state  # carry on painting
        self.show_cube(filled, f"Opened {path.name}")

    def input(self, key):
        if key == "left mouse down":
            # Dragging over the form paints; dragging anywhere else orbits.
            self.orbit.rotate_key = "nothing" if mouse.hovered_entity else "left mouse"
            if not mouse.hovered_entity:
                self.look = None  # dragging takes over from an automatic camera move
        elif key == "left mouse up":
            self.next_color()  # not while dragging, or the drag would change color
        elif key in ("x", "y"):
            self.go_to(key.upper())
        elif key == "space":
            self.view.toggle_pause()
        elif key == "right arrow":
            self.view.step_forward()
        elif key == "left arrow":
            self.view.step_back()
        elif key.upper() in FACES and not (self.view.paused and self.view.queue):
            self.initial = None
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
    # Slide the picture sideways so the cube sits to the right of the form.
    camera.perspective_lens.set_film_offset(-0.25 * camera.perspective_lens.get_film_size()[0], 0)
    return Controls()


def run():
    app = Ursina(title="Rubik solver", borderless=False, fullscreen=False, size=WINDOW_SIZE,
                 development_mode=False)
    build()
    app.run()


if __name__ == "__main__":
    run()
