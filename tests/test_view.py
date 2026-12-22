"""Checks that the 3D cube matches the model. Run with: uv run tests/test_view.py [screenshot folder]"""
import random
import sys
import tempfile
from time import monotonic, sleep
from pathlib import Path
from unittest.mock import Mock, patch

from panda3d.core import PNMImage
from ursina import Ursina, application, camera, held_keys, mouse, time

from rubik_resolver import main
from rubik_resolver.cube import COLORS, FACES, INDEX, MOVES, SOLVED, STICKERS, apply, piece, scramble, turn
from rubik_resolver.solver import find, solve


def read_scene(view):
    """Work out the cube's state only from where the stickers are and their colors."""
    names = {str(main.PAINT[COLORS[face]]): face for face in FACES}
    state = [""] * 54
    for sticker in view.stickers:
        # A sticker sits half a unit out from its piece, so one coordinate is +-1.5.
        x, y, z = sticker.world_position
        point = (x, y, -z)
        normal = tuple(round(v / 1.5) if abs(v) > 1.25 else 0 for v in point)
        pos = tuple(round(v - n / 2) for v, n in zip(point, normal))
        state[INDEX[pos, normal]] = names[str(sticker.color)]
    return "".join(state)


def snapshot(app, name):
    if len(sys.argv) > 1:
        for _ in range(3):
            app.step()
        app.win.saveScreenshot(str(Path(sys.argv[1]) / name))


def test_colors_on_screen(app, view):
    """Catches a black or blank window, which the scene checks can't see."""
    view.state = SOLVED
    view.repaint()
    for _ in range(3):
        app.step()
    image = PNMImage()
    app.win.getScreenshot().store(image)
    pixels = [image.getXel(x, y) for x in range(0, image.getXSize(), 5) for y in range(0, image.getYSize(), 5)]
    paints = {face: main.PAINT[COLORS[face]] for face in FACES}
    visible = {face for face, paint in paints.items()
               if sum(max(abs(p[i] - paint[i]) for i in range(3)) < 0.02 for p in pixels) > 100}
    assert set("UFR") <= visible, f"expected the top, front and right colors, saw {visible}"


def test_every_turn_direction(view):
    view.state = apply(SOLVED, scramble(rng=random.Random(5)))
    view.repaint()
    wrong = []
    for move in MOVES:
        before = view.state
        assert read_scene(view) == before
        view.play([move], 1, "")
        view.start_turn()
        view.pose(1)
        if read_scene(view) != turn(before, move):
            wrong.append(move)
        view.finish_turn()
    assert not wrong, f"turned the wrong way: {wrong}"


def play_all(view):
    while view.current or view.queue:
        time.dt = 0.05
        view.update()
        if not view.current:
            assert read_scene(view) == view.state


def test_full_solve(app, controls):
    view = controls.view
    controls.load(SOLVED, "")
    controls.scramble()
    controls.solve()  # queued while the scramble is still playing
    turns = len(view.queue)
    assert view.final_state() == SOLVED
    play_all(view)
    assert view.state == SOLVED == read_scene(view)
    assert controls.status.text == "Solved"
    print(f"{turns} turns played and matched")


def test_painting(app, controls):
    """Copy a scrambled cube sticker by sticker through the mouse handling, then solve it."""
    view = controls.view
    target = apply(SOLVED, scramble(rng=random.Random(9)))
    controls.load(main.BLANK, "")
    controls.solve()
    assert controls.status.text == "Stickers that still need a color: 48.", controls.status.text
    for i, face in enumerate(target):
        if i == 26:
            snapshot(app, "painting.png")
        if view.state[i] != " ":
            assert view.state[i] == face  # filled in, correctly
            continue
        controls.palette[face].on_click()
        assert controls.brush == face
        mouse.left, mouse.hovered_entity = True, view.cells[i]
        controls.update()
        mouse.left, mouse.hovered_entity = False, None
        controls.input("left mouse up")
    assert view.state == target == read_scene(view)
    assert controls.status.text == "Complete! Open Resolver and press Solve"
    assert all(controls.palette[face].text == "9/9" for face in FACES)

    # Centers can't be painted, and an impossible cube is explained instead of solved.
    controls.pick("R")
    controls.paint(4)
    assert view.state == target
    a, b = piece("U", "F")
    flipped = list(target)
    flipped[a], flipped[b] = target[b], target[a]
    controls.load("".join(flipped), "")
    controls.solve()
    assert "flipped" in controls.status.text and not view.queue
    snapshot(app, "error.png")

    controls.load(target, "")
    controls.solve()
    play_all(view)
    assert view.state == SOLVED

    # Clicking the form by accident must not disturb a cube that is being played.
    controls.scramble()
    controls.paint(0)
    assert view.queue and "Clear" in controls.status.text


def test_limits(app, controls):
    view = controls.view
    up_front, front_up = piece("U", "F")
    controls.load(SOLVED, "")
    controls.pick("R")
    controls.paint(up_front)  # painting on a solved cube starts a new one
    assert view.state.count(" ") == 47
    for wrong in "RL":  # the same color twice, and two opposite colors
        controls.pick(wrong)
        controls.paint(front_up)
        assert view.state[front_up] == " " and controls.status.text.startswith("Only "), controls.status.text
    snapshot(app, "refused.png")
    controls.pick(main.ERASER)
    controls.paint(up_front)
    assert view.state == main.BLANK

    # A color runs out after 9 stickers, and the next one is picked on release.
    controls.pick("U")
    for i in range(9):
        controls.paint(i)
    assert view.state.count("U") == 9 and controls.brush == "U"
    controls.input("left mouse up")
    assert controls.brush == "R"
    controls.pick("U")
    assert controls.brush == "R" and "All 9 yellow" in controls.status.text
    controls.paint(9 + 8)
    assert view.state[9 + 8] == "R"


def test_mouse_positions(controls):
    """Pixels measured on a screenshot must land on the stickers drawn there."""
    cells = controls.view.cells
    width, height = main.WINDOW_SIZE
    for (px, py), expected in (((189, 192), 0), ((270, 516), 35), ((67, 314), 36), ((513, 314), 47),
                               ((1000, 400), None)):  # the last one is on the 3D cube
        # Ursina ignores the mouse in hidden windows, so pretend this one is visible.
        with (patch.object(application, "window_type", "onscreen"),
              patch.object(mouse, "_mouse_watcher", Mock()),
              patch.object(type(mouse), "x", (px / width - 0.5) * width / height),
              patch.object(type(mouse), "y", 0.5 - py / height)):
            mouse.update()
        hit = cells.index(mouse.hovered_entity) if mouse.hovered_entity in cells else mouse.hovered_entity
        assert hit == expected, ((px, py), hit, expected)
        controls.input("left mouse down")
        assert controls.orbit.rotate_key == ("left mouse" if expected is None else "nothing")


def test_save_and_open(controls):
    view = controls.view
    start = apply(SOLVED, scramble(rng=random.Random(12)))
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "my cube ñ.txt"

        def reopen():
            controls.load(SOLVED, "")
            controls.open_from(file)
            assert controls.status.text == f"Opened {file.name}", controls.status.text

        # Half way through and after a solution, it is still the starting cube that is saved.
        controls.load(start, "")
        controls.solve()
        for _ in range(10):
            controls.input("right arrow")
        assert view.state != start and controls.saveable() == start
        controls.solve()  # resumes; must not forget the start
        assert controls.saveable() == start
        play_all(view)
        assert view.state == SOLVED and controls.saveable() == start
        controls.save_to(file, controls.saveable())
        reopen()
        assert view.state == start == read_scene(view)
        controls.solve()
        play_all(view)
        assert view.state == SOLVED

        # Turning a face by hand makes a new starting cube.
        controls.input("r")
        assert controls.saveable() == apply(SOLVED, "R")
        play_all(view)

        # A half-painted cube can be continued, and what was filled in still follows from the rest.
        controls.load(main.BLANK, "")
        for i in range(20):
            if view.state[i] == " ":
                controls.pick(start[i])
                controls.paint(i)
        painted, shown = controls.painted, view.state
        controls.save_to(file, controls.saveable())
        reopen()
        assert (controls.painted, view.state) == (painted, shown)
        for i in range(20, 54):
            if view.state[i] == " ":
                controls.pick(start[i])
                controls.paint(i)
        assert view.state == start

        # Bad files leave the cube alone.
        for content in (b"hello", b"\xff\xfe\x00"):
            file.write_bytes(content)
            controls.open_from(file)
            assert "not a cube file" in controls.status.text and view.state == start
        controls.open_from(Path(folder) / "missing.txt")
        assert "Could not open" in controls.status.text
        controls.save_to(Path(folder) / "no such folder" / "x.txt", start)
        assert "Could not save" in controls.status.text

        # The answer of the dialog program reaches the app; cancelling does nothing.
        controls.save_to(file, start)
        for answer, expected in ((str(file), f"Opened {file.name}"), ("", "unchanged")):
            with patch.object(main, "FILE_DIALOG", f"print({answer!r})"):
                controls.open()
                controls.status.text = "unchanged"
                deadline = monotonic() + 10
                while controls.dialog and monotonic() < deadline:
                    controls.check_dialog()
                    sleep(0.01)
            assert controls.status.text == expected, controls.status.text


def test_speed(app, controls):
    """The slider changes how long a turn takes, without waiting for the next turn."""
    def frames(speed):
        controls.load(SOLVED, "")
        controls.speed.value = main.SPEEDS.index(speed)
        assert controls.speed_text.text == f"{speed}x"
        controls.view.play(["R"], 1, "")
        count = 0
        while controls.view.queue or controls.view.current:
            time.dt = 0.01
            controls.view.update()
            count += 1
        return count

    counts = [frames(speed) for speed in main.SPEEDS]
    assert all(abs(n - 100 / speed) <= 1 for n, speed in zip(counts, main.SPEEDS)), counts
    controls.speed.value = 0
    snapshot(app, "speed.png")
    controls.speed.value = main.SPEEDS.index(1)


def test_stepping(app, controls):
    view = controls.view
    start = apply(SOLVED, scramble(rng=random.Random(3)))
    controls.load(start, "")
    controls.solve()
    plan = [step.move for step, _ in view.queue]

    def settle():
        for _ in range(100):
            time.dt = 0.05
            view.update()
        assert read_scene(view) == view.state

    controls.input("space")
    settle()
    assert view.state == start and view.paused, "paused, so nothing moves"
    assert controls.status.text.startswith(f"Next: {plan[0]} "), controls.status.text
    assert controls.why.text and controls.pause.text == "Play"
    snapshot(app, "why.png")
    for n in range(1, 6):
        controls.input("right arrow")
        settle()
        assert view.state == apply(start, plan[:n])
    for n in range(4, -1, -1):
        controls.input("left arrow")
        settle()
        assert view.state == apply(start, plan[:n])
        assert view.queue[0][0].move == plan[n] and controls.why.text
    controls.input("left arrow")  # nothing left to undo
    settle()
    assert view.state == start
    controls.input("r")  # must not mix extra turns into a paused solution
    for _ in range(3):  # faster than the animation
        controls.input("right arrow")
    for _ in range(2):
        controls.input("left arrow")
    settle()
    assert view.state == apply(start, plan[:1])
    controls.input("space")
    play_all(view)
    assert view.state == SOLVED and controls.status.text == "Solved" and controls.pause.text == "Pause"
    assert len(view.history) == len(plan)


def test_marks(app, controls):
    """X's are on the pieces each step is about and ride along; Y's stay on the places they go to."""
    view = controls.view

    def sticker_at(mark):
        """Which sticker of the 3D cube is a letter on? Shared stickers hold it off center."""
        spots = [main.to_scene(pos) + main.to_scene(normal) * 0.5 for pos, normal in STICKERS]
        return min(range(54), key=lambda i: (spots[i] - mark.world_position).length())

    def marked(letter):
        on_cube = {sticker_at(mark) for mark in view.marks[letter, False] if mark.enabled}
        on_form = {view.cells.index(mark.parent) for mark in view.marks[letter, True] if mark.enabled}
        return on_cube, on_form

    start = apply(SOLVED, scramble(rng=random.Random(6)))
    controls.load(start, "")
    assert marked("X") == marked("Y") == (set(), set())
    controls.solve()
    controls.input("space")
    for n, step in enumerate(solve(start)):
        source = {i for place in find(view.state, step.targets) for i in piece(*place)}
        goal = {i for place in step.goals for i in piece(*place)}
        assert source and marked("X") == (source, source), (n, step)
        assert goal and marked("Y") == (goal, goal), (n, step)
        if n == 17:
            snapshot(app, "mark.png")
        if step.stage == "Position yellow corners":
            snapshot(app, "marks.png")
        view.step_forward()
        view.pose(0.5)
        if n == 17:
            snapshot(app, "mark_turning.png")
        view.pose(1)
        after = turn(view.state, step.move)
        moved = {i for place in find(after, step.targets) for i in piece(*place)}
        assert marked("X")[0] == moved and marked("Y")[0] == goal, (n, step)
        view.finish_turn()
    assert view.state == SOLVED and marked("X") == marked("Y") == (set(), set())
    controls.load(SOLVED, "")


def test_go_to(app, controls):
    """After "Go to X" or "Go to Y", every marked sticker of a single piece faces the camera."""
    view = controls.view

    def settle():
        for _ in range(200):
            time.dt = 0.02
            controls.update()
            controls.orbit.update()
        assert controls.look is None

    def in_sight(i):
        pos, normal = STICKERS[i]
        out = main.to_scene(normal)
        return (camera.world_position - main.to_scene(pos) - out * 0.5).dot(out) > 0

    controls.load(SOLVED, "")
    controls.go_to("X")
    assert controls.look is None and "Press Solve" in controls.status.text
    checked = set()
    for seed in range(4):
        controls.load(apply(SOLVED, scramble(rng=random.Random(seed))), "")
        controls.solve()
        controls.input("space")
        while view.queue:
            step = view.queue[0][0]
            for key, letter in (("x", "X"), ("y", "Y")):
                stickers = view.marked()[letter]
                faces = "".join(sorted(FACES[i // 9] for i in stickers))
                if len(step.targets) == 1 and (letter, faces) not in checked:
                    controls.input(key)
                    settle()
                    assert all(in_sight(i) for i in stickers), (letter, faces, controls.orbit.rotation)
                    if "D" in faces and "B" in faces:
                        snapshot(app, "go_to.png")
                    checked.add((letter, faces))
            view.step_forward()
            view.finish_turn()
    assert len(checked) > 30, len(checked)

    # Dragging stops an automatic move.
    controls.load(apply(SOLVED, "R U F"), "")
    controls.solve()
    controls.go_to("X")
    mouse.hovered_entity = None
    controls.input("left mouse down")
    assert controls.look is None
    controls.orbit.rotation = main.Vec3(28, -35, 0)
    controls.load(SOLVED, "")


def test_reason_fits(app, controls):
    """The longest reason must stay clear of the unfolded cube and the window edge."""
    longest = max((step for seed in range(200) for step in solve(apply(SOLVED, scramble(rng=random.Random(seed))))),
                  key=lambda step: len(step.why))
    controls.load(apply(SOLVED, "R U"), "")
    controls.view.queue.append((longest, 1))
    controls.view.toggle_pause()
    snapshot(app, "longest.png")
    assert controls.why.y - controls.why.height > main.NET_TOP
    assert controls.why.x + controls.why.width < 0.85
    controls.load(SOLVED, "")


def test_keys(controls):
    controls.load(SOLVED, "")
    for key, shift in (("r", 0), ("u", 1)):
        held_keys["shift"] = shift
        controls.input(key)
    held_keys["shift"] = 0
    play_all(controls.view)
    assert controls.view.state == apply(SOLVED, "R U'")


def test_tabs(app, controls):
    """Each tab shows only its own buttons, and only the Constructor paints."""
    resolver = main.TABS[1]
    controls.load(main.BLANK, "")
    controls.tab_buttons[resolver].on_click()
    snapshot(app, "resolver.png")
    assert all(not e.enabled for e in controls.pages[main.TABS[0]]) and all(e.enabled for e in controls.pages[resolver])
    assert controls.why.text == main.RESOLVER_HINT
    mouse.hovered_entity = controls.view.cells[0]
    with patch.object(mouse, "left", True):
        controls.update()
    assert controls.view.state == main.BLANK
    controls.tab_buttons[main.TABS[0]].on_click()
    with patch.object(mouse, "left", True):
        controls.update()
    assert controls.view.state[0] == controls.brush
    mouse.hovered_entity = None
    controls.load(SOLVED, "")


if __name__ == "__main__":
    app = Ursina(window_type="offscreen", size=main.WINDOW_SIZE, development_mode=False)
    controls = main.build()
    snapshot(app, "start.png")
    test_colors_on_screen(app, controls.view)
    test_every_turn_direction(controls.view)
    test_full_solve(app, controls)
    test_painting(app, controls)
    test_limits(app, controls)
    test_mouse_positions(controls)
    test_save_and_open(controls)
    test_speed(app, controls)
    test_stepping(app, controls)
    test_marks(app, controls)
    test_go_to(app, controls)
    test_reason_fits(app, controls)
    test_keys(controls)
    test_tabs(app, controls)
    print("All checks passed")
