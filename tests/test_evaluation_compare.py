import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.evaluation_compare.script.compare import compare, load_log, summarize

TOOL = ROOT / "tools/evaluation_compare/script/compare.py"


def ghost(name, x=100.0, action="forward", **extra):
    return {
        "name": name,
        "x": x,
        "y": 200.0,
        "vx": 1.0,
        "vy": 0.0,
        "facing": 1,
        "action": action,
        **extra,
    }


def thing(object_id="rock"):
    return {"id": object_id, "tag": "rock", "x": 10, "y": 20, "visible": True, "glowing": False}


def line(frame, ghosts=None, objects=None, **extra):
    return {
        "frame": frame,
        "ghosts": ghosts if ghosts is not None else [ghost("kadoka"), ghost("maru")],
        "objects": objects if objects is not None else [thing()],
        **extra,
    }


def write(directory, name, rows):
    path = Path(directory) / name
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    return path


class CompareTests(unittest.TestCase):
    def summaries(self, python_rows, godot_rows):
        with tempfile.TemporaryDirectory() as directory:
            python = summarize(load_log(write(directory, "py.jsonl", python_rows)))
            godot = summarize(load_log(write(directory, "godot.jsonl", godot_rows)))
        return python, godot

    def test_extra_fields_and_different_values_are_notes_not_violations(self):
        python, godot = self.summaries(
            [line(0, [ghost("kadoka", turning=False, talk=""), ghost("maru")]), line(10)],
            [
                line(0, [ghost("kadoka", x=999.0, action="stop"), ghost("maru")], conversation={}),
                line(10),
            ],
        )
        report = compare(python, godot)
        self.assertEqual(report["violations"], [])
        joined = "\n".join(report["notes"])
        self.assertIn("turning", joined)
        self.assertIn("conversation", joined)
        self.assertIn("stop", joined)

    def test_different_ghost_names_or_object_ids_are_violations(self):
        python, godot = self.summaries(
            [line(0)], [line(0, [ghost("kadoka"), ghost("other")], [thing("spring")])]
        )
        text = "\n".join(compare(python, godot)["violations"])
        self.assertIn("キャラクター名", text)
        self.assertIn("配置物ID", text)

    def test_missing_required_key_and_non_numeric_position_are_violations(self):
        broken = ghost("kadoka")
        del broken["action"]
        wrong = ghost("maru")
        wrong["x"] = "10"
        python, godot = self.summaries([line(0)], [line(0, [broken, wrong])])
        text = "\n".join(compare(python, godot)["violations"])
        self.assertIn("Godot: frame 0: ghostにactionがありません", text)
        self.assertIn("xが数値ではありません", text)

    def test_frames_must_increase(self):
        python, godot = self.summaries([line(0)], [line(10), line(10)])
        self.assertIn("frameが増加していません", "\n".join(compare(python, godot)["violations"]))

    def test_malformed_logs_are_input_errors_with_the_line_number(self):
        with tempfile.TemporaryDirectory() as directory:
            cases = {
                "empty": "",
                "not json": "{oops\n",
                "not object": "[1]\n",
                "no frame": json.dumps({"ghosts": [], "objects": []}) + "\n",
                "bool frame": json.dumps({"frame": True, "ghosts": [], "objects": []}) + "\n",
                "no ghosts": json.dumps({"frame": 0, "objects": []}) + "\n",
            }
            for label, text in cases.items():
                with self.subTest(case=label):
                    path = Path(directory) / f"{label}.jsonl"
                    path.write_text(text, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_log(path)
            with self.assertRaises(ValueError):
                load_log(Path(directory) / "missing.jsonl")
            path = Path(directory) / "second.jsonl"
            path.write_text(json.dumps(line(0)) + "\n{bad\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "2行目"):
                load_log(path)


class CommandLineTests(unittest.TestCase):
    def run_tool(self, python_rows, godot_rows, *flags, cwd=None):
        with tempfile.TemporaryDirectory() as directory:
            python = write(directory, "py.jsonl", python_rows)
            godot = write(directory, "godot.jsonl", godot_rows)
            return subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    "--python-log",
                    str(python),
                    "--godot-log",
                    str(godot),
                    *flags,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=cwd or directory,
                timeout=60,
            )

    def test_compatible_logs_exit_zero_from_any_directory(self):
        result = self.run_tool([line(0)], [line(0)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("互換", result.stdout)

    def test_violation_exits_one_and_json_is_machine_readable(self):
        result = self.run_tool([line(0)], [line(0, [ghost("x")])], "--json")
        self.assertEqual(result.returncode, 1)
        self.assertTrue(json.loads(result.stdout)["violations"])

    def test_input_error_exits_two_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    "--python-log",
                    f"{directory}/a",
                    "--godot-log",
                    f"{directory}/b",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("入力エラー", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_the_real_python_log_is_compatible_with_itself(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "runtime.jsonl"
            run = subprocess.run(
                [
                    sys.executable,
                    "game.py",
                    "--test-frames",
                    "30",
                    "--seed",
                    "1",
                    "--evaluation-log",
                    str(log),
                    "--evaluation-interval",
                    "10",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=120,
                env={
                    **__import__("os").environ,
                    "SDL_VIDEODRIVER": "dummy",
                    "SDL_AUDIODRIVER": "dummy",
                },
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            result = subprocess.run(
                [sys.executable, str(TOOL), "--python-log", str(log), "--godot-log", str(log)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
