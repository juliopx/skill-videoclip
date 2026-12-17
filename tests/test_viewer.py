"""Tests of the viewer server (standard library).

Run:  python3 -m unittest discover -s tests      (from the skill folder; a few need ffmpeg)
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "viewer_server", SKILL / "scripts" / "viewer_server.py")
vs = importlib.util.module_from_spec(spec)
sys.modules["viewer_server"] = vs
spec.loader.exec_module(vs)
spec_cli = importlib.util.spec_from_file_location(
    "notes_cli", SKILL / "scripts" / "notes.py")
cli = importlib.util.module_from_spec(spec_cli)
spec_cli.loader.exec_module(cli)
cuts = vs.cuts


def write(root: Path, rel: str, content: bytes = b"x") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


class FakeProject(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()


class TestResolvePath(FakeProject):
    def setUp(self):
        super().setUp()
        for rel in ["shots/concepts/p01-a__11.png", "audio/song.mp3", "audio/vocals.wav",
                    "analysis/view-0.png", "analysis/lyrics.json", "analysis/raw.wav",
                    "scripts/batch.sh", "plan/shots.json", "edit/cut1.mp4",
                    "concepts/01-the-mountain.jpg", "shots/.hidden.png"]:
            write(self.root, rel)

    def test_allowed(self):
        for rel in ["shots/concepts/p01-a__11.png", "audio/song.mp3", "analysis/view-0.png",
                    "analysis/lyrics.json", "plan/shots.json", "edit/cut1.mp4",
                    "concepts/01-the-mountain.jpg"]:
            self.assertIsNotNone(vs.resolve_path(self.root, rel), rel)

    def test_forbidden(self):
        for rel in ["scripts/batch.sh", "audio/vocals.wav", "analysis/raw.wav",
                    "../etc/passwd", "shots/../scripts/batch.sh", "shots/.hidden.png",
                    "shots/concepts", "shots/missing.png", "", "/etc/passwd",
                    "shots/concepts/p01-a__11.png\x00"]:
            self.assertIsNone(vs.resolve_path(self.root, rel), repr(rel))

    def test_symlink_pointing_outside(self):
        outside = write(self.root, "scripts/secret.png")
        os.symlink(outside, self.root / "shots" / "link.png")
        self.assertIsNone(vs.resolve_path(self.root, "shots/link.png"))


class TestRange(unittest.TestCase):
    def test_cases(self):
        self.assertEqual(vs.parse_range("bytes=0-99", 1000), (0, 99))
        self.assertEqual(vs.parse_range("bytes=500-", 1000), (500, 999))
        self.assertEqual(vs.parse_range("bytes=-100", 1000), (900, 999))
        self.assertEqual(vs.parse_range("bytes=900-5000", 1000), (900, 999))
        self.assertEqual(vs.parse_range("bytes=0-1", 1000), (0, 1))

    def test_unsatisfiable(self):
        self.assertEqual(vs.parse_range("bytes=1000-", 1000), vs.INVALID_RANGE)
        self.assertEqual(vs.parse_range("bytes=5-2", 1000), vs.INVALID_RANGE)

    def test_ignored(self):
        self.assertIsNone(vs.parse_range(None, 1000))
        self.assertIsNone(vs.parse_range("items=0-1", 1000))
        self.assertIsNone(vs.parse_range("bytes=0-1,5-9", 1000))


class TestTitles(unittest.TestCase):
    def test_derived(self):
        self.assertEqual(vs.readable_title("p07-captain-nora", {}), "Captain nora")
        self.assertEqual(vs.readable_title("e04-hall-Of-The-throne", {}), "Hall of the throne")
        self.assertEqual(vs.readable_title("p03-witch-of-the-lighthouse-r2", {}), "Witch of the lighthouse")
        self.assertEqual(vs.readable_title("01-the-mountain", {}), "The mountain")

    def test_from_titles_json(self):
        self.assertEqual(vs.readable_title("p07-captain-nora", {"p07-captain-nora": "The captain"}), "The captain")
        self.assertEqual(vs.readable_title("p03-witch-r2", {"p03-witch": "Witch"}), "Witch")

    def test_default_categories(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(vs.concept_category("p01-hero", root), "characters")
            self.assertEqual(vs.concept_category("e01-lighthouse", root), "environments")
            self.assertEqual(vs.concept_category("o01-lantern", root), "objects")
            self.assertEqual(vs.concept_category("x-odd", root), "other")

    def test_project_categories_with_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "plan/project.json", json.dumps({"concepts": {"categories": [
                {"prefix": "p", "up_to": 6, "id": "band", "name": "The band"},
                {"prefix": "p", "id": "town", "name": "The town"},
                {"prefix": "e", "id": "environments", "name": "Environments"}]}}).encode())
            self.assertEqual(vs.concept_category("p01-hero", root), "band")
            self.assertEqual(vs.concept_category("p06-choir", root), "band")
            self.assertEqual(vs.concept_category("p07-mayor", root), "town")
            self.assertEqual(vs.concept_category("e01-lighthouse", root), "environments")
            self.assertEqual(vs.concept_category("o01-lantern", root), "other")
            self.assertEqual([c["id"] for c in vs.categories(root)], ["band", "town", "environments", "boards", "other"])


class TestConcepts(FakeProject):
    def test_groups_revisions_newest_first(self):
        for rel in ["p03-witch__11.png", "p03-witch-r2__11.png", "p03-witch-r2__42.png",
                    "p01-hero__11.png", "e01-lighthouse__11.png"]:
            write(self.root, "shots/concepts/" + rel)
        write(self.root, "shots/concepts/prev/p01-hero__11.jpg")
        write(self.root, "plan/concepts.json", json.dumps([
            {"name": "p01-hero", "prompt": "P1", "size": [2528, 1696], "seeds": [11]},
            {"name": "p03-witch", "prompt": "P3", "size": [2528, 1696], "seeds": [11]},
            {"name": "e01-lighthouse", "prompt": "E1", "size": [2688, 1536], "seeds": [11]},
        ]).encode())
        write(self.root, "plan/concepts-r2.json", json.dumps([
            {"name": "p03-witch-r2", "prompt": "P3b", "size": [2528, 1696], "seeds": [11, 42]},
        ]).encode())
        groups = vs.read_concepts(self.root)
        characters = [c["base"] for c in groups["characters"]]
        self.assertEqual(characters, ["p01-hero", "p03-witch"])
        witch = groups["characters"][1]
        self.assertEqual([v["name"] for v in witch["versions"]], ["p03-witch-r2", "p03-witch"])
        self.assertEqual(witch["versions"][0]["prompt"], "P3b")
        self.assertEqual([a["seed"] for a in witch["versions"][0]["files"]], ["11", "42"])
        self.assertEqual(witch["versions"][0]["files"][0]["w"], 2528)
        self.assertEqual(groups["environments"][0]["title"], "Lighthouse")


class TestStoryboard(unittest.TestCase):
    def test_derived_status(self):
        self.assertEqual(vs.shot_status([], None, [], None), "no_frame")
        self.assertEqual(vs.shot_status(["a"], None, [], None), "frame_candidate")
        self.assertEqual(vs.shot_status(["a"], "b", [], None), "frame_chosen")
        self.assertEqual(vs.shot_status([], "b", ["c"], None), "clip_candidate")
        self.assertEqual(vs.shot_status([], None, [], "d"), "clip_chosen")


class TestFullStatus(FakeProject):
    def test_tolerates_empty_project(self):
        status = vs.compute_status(self.root)
        self.assertIsNone(status["status"])
        self.assertEqual(status["storyboard"]["shots"], [])
        self.assertEqual(status["edits"], [])
        self.assertEqual(status["song"]["sections"], [])
        self.assertEqual(status["song"]["expected_audio"], "audio/song.mp3")
        self.assertIsNone(status["song"]["audio"])

    def test_song_from_project(self):
        write(self.root, "plan/project.json", json.dumps({"title": "Test", "audio": {"listen": "audio/x.mp3"},
            "song": {"duration": 12.5, "bar": {"start": 0.5, "duration": 2.0, "bpm": 120},
                     "sections": [{"id": "intro", "name": "Intro", "start": 0, "end": 4}],
                     "markers": [{"t": 3.0, "text": "Hit"}]}}).encode())
        write(self.root, "audio/x.mp3")
        status = vs.compute_status(self.root)
        self.assertEqual(status["song"]["duration"], 12.5)
        self.assertEqual(status["song"]["audio"], "audio/x.mp3")
        self.assertEqual(status["song"]["sections"][0]["id"], "intro")
        self.assertEqual(status["project"]["title"], "Test")
        self.assertIsNotNone(vs.resolve_path(self.root, "audio/x.mp3"))
        self.assertIsNone(vs.resolve_path(self.root, "audio/song.mp3"))

    def test_shots_with_files(self):
        write(self.root, "plan/shots.json", json.dumps([
            {"id": "P01", "start": 0, "end": 4, "section": "intro", "title": "A"},
            {"id": "P02", "start": 4, "end": 8, "section": "intro", "title": "B"},
        ]).encode())
        write(self.root, "shots/storyboard/P01__11.png")
        write(self.root, "shots/storyboard/P01__42.png")
        write(self.root, "shots/storyboard/P01.png")
        write(self.root, "shots/clips/P01__11.mp4")
        write(self.root, "shots/storyboard/P02__11.png")
        write(self.root, "shots/storyboard/P010__11.png")
        status = vs.compute_status(self.root)
        p1, p2 = status["storyboard"]["shots"]
        self.assertEqual(p1["status"], "clip_candidate")
        self.assertEqual(len(p1["frames"]), 2)
        self.assertEqual(p1["chosen_frame"]["path"], "shots/storyboard/P01.png")
        self.assertEqual(p2["status"], "frame_candidate")
        self.assertEqual(len(p2["frames"]), 1)
        counters = status["counters"]
        self.assertEqual((counters["shots"], counters["with_frame"], counters["with_clip"]), (2, 2, 1))



TEST_DURATION = 6.0  # 144 frames


class ProjectWithShots(FakeProject):
    """p01 chosen clip, p02 candidate, (gap 3.5-4), p03 frame only, p04 nothing, (gap 5.5-6)."""

    def setUp(self):
        super().setUp()
        self.shots = [{"id": "p01", "start": 0.0, "end": 2.3}, {"id": "p02", "start": 2.3, "end": 3.5},
                      {"id": "p03", "start": 4.0, "end": 5.0}, {"id": "p04", "start": 5.0, "end": 5.5}]
        write(self.root, "plan/shots.json", json.dumps(self.shots).encode())
        write(self.root, "shots/clips/p01.mp4", b"clip")
        write(self.root, "shots/clips/p02__11.mp4", b"cand")
        write(self.root, "shots/storyboard/p03__7.png", b"frame")
        write(self.root, "plan/project.json", json.dumps({"song": {"duration": TEST_DURATION}}).encode())

    def edit(self, data):
        write(self.root, "plan/edit.json", json.dumps(data).encode())

    def line(self):
        return dict(cuts.timeline(self.root, TEST_DURATION))

    def stale(self, ids=None):
        return [i for i, _ in cuts.stale(self.root, ids, TEST_DURATION)]

    def make_cut(self, pid):
        """A cut "rendered" by hand with today's recipe."""
        r = self.line()[pid]
        write(self.root, f"edit/cuts/{pid}.mp4", b"cut")
        write(self.root, f"edit/cuts/{pid}.json", json.dumps(r).encode())
        return r

    def make_every_cut(self):
        for pid in self.line():
            self.make_cut(pid)

    def make_all(self):
        write(self.root, "edit/cuts/all.mp4", b"all")
        write(self.root, "edit/cuts/all.json",
              json.dumps(cuts.all_recipe(self.root, TEST_DURATION)).encode())


class TestCuts(ProjectWithShots):
    """Recipe and staleness of the per-shot cuts, and the "cut" field of the status (no ffmpeg)."""

    def test_the_timeline_has_no_gaps_and_adds_up_to_the_song(self):
        line = cuts.timeline(self.root, TEST_DURATION)
        self.assertEqual([i for i, _ in line], ["p01", "p02", "_gap-84", "p03", "p04", "_gap-132"])
        self.assertEqual([r["n"] for _, r in line], [55, 29, 12, 24, 12, 12])
        self.assertEqual(sum(r["n"] for _, r in line), round(TEST_DURATION * 24))

    def test_leading_gap(self):
        self.shots[0].update(start=0.5)
        write(self.root, "plan/shots.json", json.dumps(self.shots).encode())
        first = cuts.timeline(self.root, TEST_DURATION)[0]
        self.assertEqual((first[0], first[1]["n"], first[1]["type"]), ("_gap-0", 12, "black"))

    def test_recipe_types(self):
        line = self.line()
        self.assertEqual([line[i]["type"] for i in ("p01", "p02", "p03", "p04", "_gap-84")],
                         ["clip", "clip", "still", "black", "black"])
        self.assertEqual(line["p03"]["source"], "shots/storyboard/p03__7.png")
        self.assertNotIn("source", line["p04"])

    def test_source_chosen_before_candidate(self):
        self.assertEqual(cuts.clip_source(self.root, "p01").name, "p01.mp4")
        self.assertEqual(cuts.clip_source(self.root, "p02").name, "p02__11.mp4")
        self.assertIsNone(cuts.clip_source(self.root, "p03"))
        write(self.root, "shots/clips/p01__99.mp4")
        self.assertEqual(cuts.clip_source(self.root, "p01").name, "p01.mp4")
        write(self.root, "shots/storyboard/p03.png", b"chosen")
        self.assertEqual(cuts.still_source(self.root, "p03").name, "p03.png")

    def test_decision_number_and_dict(self):
        self.assertEqual(cuts.decide(None), (0.0, 1.0, None))
        self.assertEqual(cuts.decide(1.8), (1.8, 1.0, None))
        self.assertEqual(cuts.decide({"in": 0.46, "reverse": 2.0, "speed": 2.0}), (0.46, 2.0, 2.0))

    def test_lift_moves_the_crop_window(self):
        self.assertEqual(cuts.lift(1.8), 0)
        self.assertEqual(cuts.lift({"in": 0, "lift": 70}), 70)
        self.assertEqual(cuts.lift({"lift": 500}), 103)
        normal = cuts.recipe(self.root, self.shots[0], {"p01": {"in": 0.5}})
        self.assertNotIn("lift", normal)
        r = cuts.recipe(self.root, self.shots[0], {"p01": {"in": 0.5, "lift": 70}})
        self.assertEqual(r["lift"], 70)
        self.assertIn("crop=1344:562:0:33,", cuts.cut_filter(r))
        self.assertIn("crop=1344:562,", cuts.cut_filter(normal))

    def test_recipe_collects_decisions_and_source(self):
        r = cuts.recipe(self.root, self.shots[0], {"p01": {"in": 0.5, "speed": 1.7}})
        self.assertEqual((r["source"], r["in"], r["speed"], r["reverse"], r["n"]),
                         ("shots/clips/p01.mp4", 0.5, 1.7, None, 55))
        self.assertEqual(r["bytes"], 4)

    def test_a_clip_beats_a_frame(self):
        write(self.root, "shots/clips/p03.mp4", b"new clip")
        self.assertEqual(self.line()["p03"]["type"], "clip")

    def test_filters_by_type(self):
        r = cuts.recipe(self.root, self.shots[0], {"p01": {"in": 0.46, "reverse": 2.0, "speed": 2.0}})
        f = cuts.cut_filter(r)
        self.assertTrue(f.startswith("trim=duration=2.000,reverse,setpts=PTS-STARTPTS,setpts=PTS/2.0,fps=24"))
        self.assertIn("crop=1344:562", f)
        self.assertIn("trim=end_frame=55", f)
        still = cuts.cut_filter(self.line()["p03"])
        self.assertIn("force_original_aspect_ratio=increase", still)
        self.assertIn("crop=1344:562", still)
        self.assertNotIn("reverse", cuts.cut_filter(self.line()["_gap-84"]))

    def test_ffmpeg_command_by_type_and_shared_encoding(self):
        commands = {i: cuts.ffmpeg_command(self.root, r, Path("/x.mp4")) for i, r in self.line().items()}
        self.assertIn("-ss", commands["p01"])
        self.assertIn("-loop", commands["p03"])
        self.assertIn("lavfi", commands["p04"])
        for command in commands.values():  # same parameters: they can be joined without re-encoding
            self.assertEqual(command[command.index("-c:v"):], commands["p01"][commands["p01"].index("-c:v"):])
            self.assertEqual(command[command.index("-bf") + 1], "0")

    def test_staleness(self):
        self.assertEqual(self.stale(), ["p01", "p02", "_gap-84", "p03", "p04", "_gap-132"])
        self.make_every_cut()
        self.assertEqual(self.stale(), [])
        self.edit({"p01": 0.5})  # the decision changes
        self.assertEqual(self.stale(), ["p01"])
        self.make_cut("p01")
        write(self.root, "shots/clips/p02__11.mp4", b"another different clip")  # the source changes
        self.assertEqual(self.stale(), ["p02"])
        self.make_cut("p02")
        write(self.root, "shots/storyboard/p03__7.png", b"another frame, longer")
        self.assertEqual(self.stale(), ["p03"])

    def test_stale_if_the_duration_changes_or_the_cut_is_missing(self):
        self.make_every_cut()
        self.shots[0]["end"] = 2.5
        write(self.root, "plan/shots.json", json.dumps(self.shots).encode())
        self.assertIn("p01", self.stale())
        self.make_every_cut()
        (self.root / "edit/cuts/p01.mp4").unlink()
        self.assertEqual(self.stale(), ["p01"])

    def test_stale_with_ids(self):
        self.assertEqual(self.stale(["p02", "p03"]), ["p02", "p03"])

    def test_status_cut_only_if_up_to_date(self):
        self.make_cut("p01")
        self.make_cut("p03")
        p1, p2, p3, p4 = vs.compute_status(self.root)["storyboard"]["shots"]
        self.assertEqual(p1["cut"]["path"], "edit/cuts/p01.mp4")
        self.assertEqual(p1["cut"]["type"], "video")
        self.assertRegex(p1["cut"]["version"], r"^\d+-\d+$")
        self.assertIsNone(p2["cut"])
        self.assertIsNotNone(p3["cut"])  # the frame-only one has a cut too
        self.assertIsNone(p4["cut"])
        self.edit({"p01": 1.0})
        self.assertIsNone(vs.compute_status(self.root)["storyboard"]["shots"][0]["cut"])

    def test_the_version_changes_with_every_build(self):
        self.make_cut("p01")
        before = vs.compute_status(self.root)["storyboard"]["shots"][0]["cut"]["version"]
        write(self.root, "edit/cuts/p01.mp4", b"a longer cut")
        after = vs.compute_status(self.root)["storyboard"]["shots"][0]["cut"]["version"]
        self.assertNotEqual(before, after)

    def test_covers_for_download(self):
        write(self.root, "artwork/trailer/a.jpg", b"jpg")
        write(self.root, "artwork/downloads.json", json.dumps([
            {"path": "artwork/trailer/a.jpg", "title": "Trailer"}, {"path": "artwork/missing.jpg"},
            {"path": "plan/shots.json", "title": "outside artwork"}, "junk"]).encode())
        covers = vs.compute_status(self.root)["covers"]
        self.assertEqual([(p["path"], p["title"]) for p in covers], [("artwork/trailer/a.jpg", "Trailer")])
        self.assertIsNotNone(vs.resolve_path(self.root, "artwork/trailer/a.jpg"))
        self.assertIsNone(vs.resolve_path(self.root, "artwork/downloads.json"))

    def test_cuts_do_not_count_as_edits(self):
        self.make_every_cut()
        self.make_all()
        self.assertEqual(vs.compute_status(self.root)["edits"], [])

    def test_f_serves_the_cuts(self):
        self.make_cut("p01")
        self.assertIsNotNone(vs.resolve_path(self.root, "edit/cuts/p01.mp4"))
        self.assertIsNone(vs.resolve_path(self.root, "edit/cuts/.ffmpeg.lock"))


class TestContinuousEdit(ProjectWithShots):
    """all.mp4: up to date only if every cut is and the list of cuts matches."""

    def test_no_file_is_none(self):
        self.make_every_cut()
        self.assertIsNone(vs.compute_status(self.root)["continuous_edit"])
        self.assertFalse(cuts.all_up_to_date(self.root, TEST_DURATION))

    def test_up_to_date_with_version(self):
        self.make_every_cut()
        self.make_all()
        ce = vs.compute_status(self.root)["continuous_edit"]
        self.assertEqual((ce["path"], ce["type"]), ("edit/cuts/all.mp4", "video"))
        self.assertRegex(ce["version"], r"^\d+-\d+$")

    def test_recipe_ordered_list_with_fingerprints(self):
        r = cuts.all_recipe(self.root, TEST_DURATION)
        self.assertEqual([i for i, _ in r["cuts"]], ["p01", "p02", "_gap-84", "p03", "p04", "_gap-132"])

    def test_stale_if_a_cut_changes(self):
        self.make_every_cut()
        self.make_all()
        self.edit({"p02": 0.7})  # a cut goes stale: the continuous one no longer holds
        # a stale one is still offered (the player does not fall back to shot by shot), marked as such
        self.assertFalse(vs.compute_status(self.root)["continuous_edit"]["up_to_date"])
        self.make_cut("p02")  # the cut is redone but the continuous one is still not rebuilt
        self.assertFalse(cuts.all_up_to_date(self.root, TEST_DURATION))
        self.make_all()
        self.assertTrue(cuts.all_up_to_date(self.root, TEST_DURATION))

    def test_stale_if_the_list_changes(self):
        self.make_every_cut()
        self.make_all()
        self.shots.append({"id": "p05", "start": 5.5, "end": 6.0})
        write(self.root, "plan/shots.json", json.dumps(self.shots).encode())
        self.assertFalse(cuts.all_up_to_date(self.root, TEST_DURATION))

    def test_build_only_with_every_cut_up_to_date(self):
        self.make_every_cut()
        (self.root / "edit/cuts/p02.mp4").unlink()
        self.assertFalse(cuts.build_all(self.root, TEST_DURATION, "/does/not/exist"))

    def test_build_does_not_repeat_if_up_to_date(self):
        self.make_every_cut()
        self.make_all()
        self.assertFalse(cuts.build_all(self.root, TEST_DURATION, "/does/not/exist"))

    def test_join_command_without_re_encoding(self):
        commands = []
        original = cuts.subprocess.run

        def fake(command, **kw):
            commands.append(command)
            target = Path(command[-1])
            listing = Path(command[command.index("-i") + 1]).read_text()
            commands.append(listing)
            target.write_bytes(b"all")

        cuts.subprocess.run = fake
        self.addCleanup(setattr, cuts.subprocess, "run", original)
        self.make_every_cut()
        self.assertTrue(cuts.build_all(self.root, TEST_DURATION, "ffmpeg"))
        self.assertEqual(commands[0][commands[0].index("-c") + 1], "copy")
        self.assertIn("concat", commands[0])
        paths = [l.split("'")[1] for l in commands[1].splitlines()]
        self.assertEqual([Path(p).stem for p in paths], ["p01", "p02", "_gap-84", "p03", "p04", "_gap-132"])
        self.assertTrue(cuts.all_up_to_date(self.root, TEST_DURATION))


class TestCutsWorker(ProjectWithShots):
    """The background thread: skips recent sources, retries once and does not repeat what is up to date."""

    def setUp(self):
        super().setUp()
        old = time.time() - 60
        for f in list((self.root / "shots/clips").glob("*.mp4")) + list((self.root / "shots/storyboard").glob("*.png")):
            os.utime(f, (old, old))
        self.calls = []
        self.fail = False
        self.alls = 0
        original = cuts.render
        original_all = cuts.build_all

        def fake(root, pid, r, ffmpeg=None, timeout=0):
            self.calls.append(pid)
            if self.fail:
                raise RuntimeError("fails")
            write(root, f"edit/cuts/{pid}.mp4", b"cut")
            write(root, f"edit/cuts/{pid}.json", json.dumps(r).encode())

        def fake_all(root, duration, ffmpeg=None, timeout=0):
            self.alls += 1
            self.make_all()
            return True

        cuts.render = fake
        cuts.build_all = fake_all
        self.addCleanup(setattr, cuts, "render", original)
        self.addCleanup(setattr, cuts, "build_all", original_all)
        self.worker = vs.CutsWorker(self.root)

    def test_renders_once_then_builds_the_continuous_edit(self):
        self.assertEqual(self.worker.run_pass(), 6)
        self.assertEqual(self.calls, ["p01", "p02", "_gap-84", "p03", "p04", "_gap-132"])
        self.assertEqual(self.alls, 1)
        self.assertEqual(self.worker.run_pass(), 0)
        self.assertEqual(self.alls, 1)

    def test_does_not_build_the_continuous_edit_if_a_cut_is_missing(self):
        self.fail = True
        self.worker.run_pass()
        self.assertEqual(self.alls, 0)

    def test_rebuilds_the_continuous_edit_when_a_cut_changes(self):
        self.worker.run_pass()
        self.edit({"p01": 0.5})
        self.worker.run_pass()
        self.assertEqual((self.calls.count("p01"), self.alls), (2, 2))

    def test_skips_a_source_being_written(self):
        os.utime(self.root / "shots/clips/p01.mp4")  # now
        self.worker.run_pass()
        self.assertNotIn("p01", self.calls)
        self.assertEqual(self.alls, 0)  # with a cut pending there is no continuous edit

    def test_retries_only_once_per_recipe(self):
        self.fail = True
        for _ in range(4):
            self.worker.run_pass()
        self.assertEqual(self.calls.count("p01"), 2)
        write(self.root, "shots/clips/p01.mp4", b"new")  # new recipe
        os.utime(self.root / "shots/clips/p01.mp4", (time.time() - 60,) * 2)
        self.worker.run_pass()
        self.assertEqual(self.calls.count("p01"), 3)

    def test_wake_does_not_block_and_finishes(self):
        self.worker.wake()
        self.worker._thread.join(5)
        self.assertEqual(self.calls, ["p01", "p02", "_gap-84", "p03", "p04", "_gap-132"])


class TestHTTP(FakeProject):
    def setUp(self):
        super().setUp()
        write(self.root, "audio/song.mp3", bytes(range(256)) * 4)
        write(self.root, "scripts/batch.sh", b"secret")

        class TestHandler(vs.Handler):
            root = self.root
            status_cache = vs.StatusCache(self.root)

            def log_message(self, *args):
                pass

        self.server = vs.Server(("127.0.0.1", 0), TestHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def get(self, route, headers=None):
        request = urllib.request.Request(self.base + route, headers=headers or {})
        try:
            with urllib.request.urlopen(request) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_partial_range(self):
        status, headers, body = self.get("/f/audio/song.mp3", {"Range": "bytes=10-19"})
        self.assertEqual(status, 206)
        self.assertEqual(headers["Content-Range"], "bytes 10-19/1024")
        self.assertEqual(body, bytes(range(10, 20)))

    def test_download_as_attachment(self):
        status, headers, _ = self.get("/f/audio/song.mp3?download=1")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Disposition"], 'attachment; filename="song.mp3"')
        self.assertEqual(headers["Content-Type"], "application/octet-stream")
        _, headers, _ = self.get("/f/audio/song.mp3")
        self.assertNotIn("Content-Disposition", headers)

    def test_unsatisfiable_range(self):
        status, headers, _ = self.get("/f/audio/song.mp3", {"Range": "bytes=5000-"})
        self.assertEqual(status, 416)
        self.assertEqual(headers["Content-Range"], "bytes */1024")

    def test_outside_the_whitelist(self):
        for route in ["/f/scripts/batch.sh", "/f/../scripts/batch.sh", "/f/%2e%2e/scripts/batch.sh",
                      "/m/scripts/batch.sh", "/status.json"]:
            self.assertEqual(self.get(route)[0], 404, route)

    def test_api_status_no_cache_and_with_etag(self):
        status, headers, body = self.get("/api/status")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("song", json.loads(body))
        self.assertEqual(self.get("/api/status", {"If-None-Match": headers["ETag"]})[0], 304)

    def post(self, route, body=None, headers=None, raw=None, method="POST"):
        data = raw if raw is not None else json.dumps(body).encode()
        all_headers = {"Content-Type": "application/json"}
        all_headers.update(headers or {})
        request = urllib.request.Request(self.base + route, data=data, headers=all_headers, method=method)
        try:
            with urllib.request.urlopen(request) as r:
                return r.status, dict(r.headers), json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), json.loads(e.read())

    def test_notes_empty_and_no_cache(self):
        status, headers, body = self.get("/api/notes")
        self.assertEqual((status, json.loads(body)), (200, []))
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_notes_create_list_delete(self):
        status, _, note = self.post("/api/notes", {"key": "shot/p03", "file": "shots/storyboard/p03.png",
                                                   "text": "notes test", "verdict": "ok"})
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(self.get("/api/notes")[2]), [note])
        status, _, resp = self.post(f"/api/notes/{note['id']}/delete", {})
        self.assertEqual((status, resp["ok"]), (200, True))
        self.assertEqual(json.loads(self.get("/api/notes")[2]), [])
        self.assertEqual((self.root / "viewer" / "notes.json").read_text(), "[]\n")

    def test_notes_http_validation(self):
        cases = [({"key": "bad", "text": "x"}, 400), ({"key": "general"}, 400),
                 ({"key": "general", "text": "x" * 2001}, 400)]
        for body, code in cases:
            status, _, resp = self.post("/api/notes", body)
            self.assertEqual(status, code)
            self.assertIn("error", resp)
        self.assertEqual(self.post("/api/notes", raw=b"{broken")[0], 400)
        self.assertEqual(self.post("/api/notes", {"key": "general", "text": "x"},
                                   {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.post("/api/notes", {"key": "general", "text": "x" * 9000})[0], 413)
        self.assertEqual(json.loads(self.get("/api/notes")[2]), [])

    def test_notes_cross_origin(self):
        body = {"key": "general", "text": "x"}
        for origin in ["http://bad.example", "null", "http://127.0.0.1:1"]:
            self.assertEqual(self.post("/api/notes", body, {"Origin": origin})[0], 403, origin)
        own = self.base
        self.assertEqual(self.post("/api/notes", body, {"Origin": own})[0], 201)
        self.assertEqual(len(json.loads(self.get("/api/notes")[2])), 1)

    def test_notes_delete_rules(self):
        _, _, note = self.post("/api/notes", {"key": "general", "text": "x"})
        vs.answer_note(self.root, note["id"], "done")
        self.assertEqual(self.post(f"/api/notes/{note['id']}/delete", {})[0], 409)
        self.assertEqual(self.post("/api/notes/aaaaaa/delete", {})[0], 404)
        self.assertEqual(self.post(f"/api/notes/{note['id']}/delete", {}, {"Origin": "http://bad"})[0], 403)
        self.assertEqual(self.post("/api/notes/zzzzzz/delete", {})[0], 404)
        self.assertEqual(len(json.loads(self.get("/api/notes")[2])), 1)

    def test_notes_do_not_leak_the_lock_file(self):
        self.post("/api/notes", {"key": "general", "text": "x"})
        for route in ["/viewer/notes.json", "/f/viewer/notes.json", "/notes.json"]:
            self.assertEqual(self.get(route)[0], 404, route)


class TestNotesStore(FakeProject):
    def note(self, **extra):
        body = {"key": "shot/p07", "file": "shots/storyboard/p07__11.png",
                "text": "  more light  ", "verdict": "change"}
        body.update(extra)
        return vs.create_note(self.root, body)

    def test_creates_and_saves_to_disk(self):
        n = self.note()
        self.assertEqual(n["text"], "more light")
        self.assertEqual((n["handled"], n["answer"]), (False, None))
        self.assertRegex(n["id"], r"^[0-9a-f]{6}$")
        on_disk = json.loads((self.root / "viewer" / "notes.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk, [n])
        self.assertEqual([p.name for p in (self.root / "viewer").iterdir() if p.name.endswith(".tmp")], [])

    def test_distinct_ids_and_order(self):
        a, b = self.note(text="a"), self.note(text="b")
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual([n["text"] for n in vs.read_notes(self.root)], ["a", "b"])

    def test_valid_keys(self):
        # the last one is a non-ASCII file name (Unicode \w), written with escapes
        for key in ["general", "shot/p01", "shot/p47b", "shot/P01", "section/storyboard", "section/phase-analysis",
                    "file/concepts/01 the mountain.jpg", "file/shots/experiments/sync/\u00f1and\u00fa__5.png"]:
            vs.create_note(self.root, {"key": key, "text": "x"})

    def test_invalid_keys(self):
        for key in ["", None, 5, "shot/", "shot/a b", "shot/" + "a" * 40, "shot/p01\n", "other",
                    "file/", "file/../etc/passwd", "file/a..b.png", "file/" + "a" * 201,
                    "section/", "section/Upper", "section/" + "a" * 41, "general/x", "file/a\nb"]:
            with self.assertRaises(vs.NoteError, msg=repr(key)) as c:
                vs.create_note(self.root, {"key": key, "text": "x"})
            self.assertEqual(c.exception.code, 400)
        self.assertFalse((self.root / "viewer" / "notes.json").exists())

    def test_invalid_fields(self):
        bad = [{"text": "x" * 2001}, {"text": "   ", "verdict": None}, {"text": "", "verdict": "maybe"},
               {"text": 5}, {"text": "x", "file": "../x.png"}, {"text": "x", "file": 3},
               {"text": "x", "verdict": ["ok"]}]
        for extra in bad:
            with self.assertRaises(vs.NoteError, msg=repr(extra)):
                vs.create_note(self.root, dict({"key": "general"}, **extra))
        with self.assertRaises(vs.NoteError):
            vs.create_note(self.root, ["not", "object"])

    def test_verdict_only_or_text_only(self):
        self.assertEqual(vs.create_note(self.root, {"key": "general", "verdict": "ok"})["text"], "")
        self.assertEqual(vs.create_note(self.root, {"key": "general", "text": "x" * 2000})["verdict"], None)

    def test_delete_only_if_not_handled(self):
        a, b = self.note(), self.note()
        vs.delete_note(self.root, a["id"])
        self.assertEqual([n["id"] for n in vs.read_notes(self.root)], [b["id"]])
        vs.answer_note(self.root, b["id"], "done")
        with self.assertRaises(vs.NoteError) as c:
            vs.delete_note(self.root, b["id"])
        self.assertEqual(c.exception.code, 409)
        with self.assertRaises(vs.NoteError) as c:
            vs.delete_note(self.root, "aaaaaa")
        self.assertEqual(c.exception.code, 404)

    def test_damaged_file_is_not_overwritten(self):
        write(self.root, "viewer/notes.json", b"{not json")
        with self.assertRaises(vs.NoteError) as c:
            self.note()
        self.assertEqual(c.exception.code, 500)
        self.assertEqual((self.root / "viewer" / "notes.json").read_bytes(), b"{not json")

    def test_concurrent_writes_do_not_lose_notes(self):
        threads = [threading.Thread(target=self.note, kwargs={"text": str(i)}) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len({n["id"] for n in vs.read_notes(self.root)}), 20)


class TestNotesCLI(FakeProject):
    def run_cli(self, *args):
        out = io.StringIO()
        code = cli.main(list(args), root=self.root, out=out)
        return code, out.getvalue()

    def test_pending_empty_and_order(self):
        self.assertIn("No pending notes", self.run_cli("pending")[1])
        vs.save_notes(self.root, [
            {"id": "bbbbbb", "key": "general", "file": None, "text": "second", "verdict": None,
             "date": "2026-12-13T11:00:00+01:00", "handled": False, "answer": None},
            {"id": "aaaaaa", "key": "shot/p02", "file": "shots/storyboard/p02__3.png", "text": "first",
             "verdict": "change", "date": "2026-12-13T10:00:00+01:00", "handled": False, "answer": None},
            {"id": "cccccc", "key": "general", "file": None, "text": "old", "verdict": "ok",
             "date": "2026-12-12T10:00:00+01:00", "handled": True, "answer": "ok"},
        ])
        code, out = self.run_cli("pending")
        self.assertEqual(code, 0)
        self.assertLess(out.index("aaaaaa"), out.index("bbbbbb"))
        self.assertNotIn("cccccc", out)
        self.assertIn("CHANGE", out)
        self.assertIn("shots/storyboard/p02__3.png", out)
        self.assertIn("cccccc", self.run_cli("all")[1])

    def test_answer_and_handle(self):
        a = vs.create_note(self.root, {"key": "general", "text": "one"})
        b = vs.create_note(self.root, {"key": "general", "text": "two"})
        code, _ = self.run_cli("answer", a["id"], "Done, see v2")
        self.assertEqual(code, 0)
        note = next(n for n in vs.read_notes(self.root) if n["id"] == a["id"])
        self.assertEqual((note["handled"], note["answer"]), (True, "Done, see v2"))
        self.assertEqual(self.run_cli("handle", b["id"])[0], 0)
        note = next(n for n in vs.read_notes(self.root) if n["id"] == b["id"])
        self.assertEqual((note["handled"], note["answer"]), (True, None))
        self.assertIn("No pending notes", self.run_cli("pending")[1])

    def test_errors(self):
        self.assertEqual(self.run_cli("answer", "aaaaaa", "x")[0], 1)
        a = vs.create_note(self.root, {"key": "general", "text": "one"})
        self.assertEqual(self.run_cli("answer", a["id"], "  ")[0], 1)
        self.assertEqual(self.run_cli("handle", a["id"], "aaaaaa")[0], 1)  # one does not exist: none is touched
        self.assertFalse(vs.read_notes(self.root)[0]["handled"])
        self.assertEqual(cli.main(["nothing"], root=self.root, out=io.StringIO()), 2)


if __name__ == "__main__":
    unittest.main()
