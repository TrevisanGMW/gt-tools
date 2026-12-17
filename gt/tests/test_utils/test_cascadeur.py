"""
Unit tests for the Cascadeur launch helpers and the in-Cascadeur job runner.

Nothing here starts Cascadeur. The runner tests run outside Cascadeur, where the
csc module is missing, to check that failures still produce a result file.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

# Import Tested Scripts
tools_root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
if tools_root_dir not in sys.path:
    sys.path.append(tools_root_dir)
import gt.utils.cascadeur as utils_cascadeur


class TestCascadeurLaunchHelpers(unittest.TestCase):
    """Tests command, job, and log helpers."""

    def setUp(self):
        """Creates a temporary folder."""
        self.temp_dir = tempfile.mkdtemp(prefix="gt_test_cascadeur_")

    def tearDown(self):
        """Removes the temporary folder."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_bootstrap_code_compiles_and_names_paths(self):
        runner_path = "C:\\tools\\gt\\utils\\cascadeur.py"
        job_path = "C:\\temp\\job folder\\job.json"

        code = utils_cascadeur.build_bootstrap_code(runner_path, job_path)

        compile(code, "<bootstrap>", "exec")
        expected = "'C:/tools/gt/utils/cascadeur.py'"
        self.assertIn(expected, code)
        expected = "'C:/temp/job folder/job.json'"
        self.assertIn(expected, code)
        self.assertIn(utils_cascadeur.JOB_PATH_GLOBAL_NAME, code)
        self.assertNotIn("\n", code)

    def test_bootstrap_code_runs_runner_with_job_path(self):
        runner_path = os.path.join(self.temp_dir, "runner.py")
        output_path = os.path.join(self.temp_dir, "seen.txt")
        with open(runner_path, "w", encoding="utf-8") as runner_file:
            runner_file.write(
                f"with open({output_path!r}, 'w') as handle:\n"
                f"    handle.write(globals()['{utils_cascadeur.JOB_PATH_GLOBAL_NAME}'] + __name__)\n"
            )

        exec(utils_cascadeur.build_bootstrap_code(runner_path, "C:/jobs/job.json"), {})

        with open(output_path, "r", encoding="utf-8") as output_file:
            result = output_file.read()
        expected = "C:/jobs/job.json__main__"
        self.assertEqual(expected, result)

    def test_launch_command_uses_run_python_code_flag(self):
        command = utils_cascadeur.build_launch_command("C:/Cascadeur/cascadeur.exe", "C:/job.json")

        expected = "C:/Cascadeur/cascadeur.exe"
        self.assertEqual(expected, command[0])
        expected = utils_cascadeur.RUN_PYTHON_CODE_FLAG
        self.assertEqual(expected, command[1])
        expected = 3
        self.assertEqual(expected, len(command))

    def test_job_data_makes_paths_absolute(self):
        job_data = utils_cascadeur.build_job_data("scripts/run.py", "input.casc", "", task_name="Task")

        expected = os.path.abspath("scripts/run.py").replace("\\", "/")
        self.assertEqual(expected, job_data["script_path"])
        expected = os.path.abspath("input.casc").replace("\\", "/")
        self.assertEqual(expected, job_data["input_path"])
        expected = ""
        self.assertEqual(expected, job_data["output_path"])
        expected = "Task"
        self.assertEqual(expected, job_data["task_name"])
        expected = utils_cascadeur.OPEN_INPUT_AUTO
        self.assertEqual(expected, job_data["open_input_mode"])

    def test_extract_error_lines_keeps_only_errors(self):
        log_text = (
            "2026-11-27 16:00:00,000 INFO started\n"
            "2026-11-27 16:00:01,000 ERROR [event_log.cpp:33] RuntimeError: bad frame\n"
            "0# boost::stacktrace in logger_lib\n"
        )

        result = utils_cascadeur.extract_error_lines(log_text)

        expected = ["2026-11-27 16:00:01,000 ERROR [event_log.cpp:33] RuntimeError: bad frame"]
        self.assertEqual(expected, result)

    def test_read_new_log_text_starts_at_offset(self):
        log_path = os.path.join(self.temp_dir, "cascadeur_log.log")
        with open(log_path, "w", encoding="utf-8") as log_file:
            log_file.write("old line\n")
        offset = utils_cascadeur.get_file_size(log_path)
        with open(log_path, "a", encoding="utf-8") as log_file:
            log_file.write("new line\n")

        result = utils_cascadeur.read_new_log_text(log_path, offset)

        expected = "new line\n"
        self.assertEqual(expected, result.replace("\r\n", "\n"))

    def test_read_json_file_returns_empty_dict_for_bad_content(self):
        json_path = os.path.join(self.temp_dir, "bad.json")
        with open(json_path, "w", encoding="utf-8") as json_file:
            json_file.write("not json")

        result = utils_cascadeur.read_json_file(json_path)

        expected = {}
        self.assertEqual(expected, result)

    def test_remove_isolated_launch_path_keeps_real_folders(self):
        real_folder = os.path.join(self.temp_dir, "instance_real")
        os.makedirs(real_folder)

        result = utils_cascadeur.remove_isolated_launch_path(real_folder)

        expected = False
        self.assertEqual(expected, result)
        self.assertTrue(os.path.isdir(real_folder))

    def test_cleanup_ignores_real_and_unprefixed_folders(self):
        os.makedirs(os.path.join(self.temp_dir, "instance_real"))
        os.makedirs(os.path.join(self.temp_dir, "other"))

        result = utils_cascadeur.cleanup_stale_instance_links(self.temp_dir, max_age_seconds=0)

        expected = []
        self.assertEqual(expected, result)
        expected = ["instance_real", "other"]
        self.assertEqual(expected, sorted(os.listdir(self.temp_dir)))

    @unittest.skipUnless(sys.platform == "win32", "Directory junctions are Windows only.")
    def test_isolated_launch_path_junction_is_removed_without_touching_install(self):
        install_dir = os.path.join(self.temp_dir, "install")
        os.makedirs(install_dir)
        executable_path = os.path.join(install_dir, "cascadeur.exe")
        with open(executable_path, "w", encoding="utf-8") as executable_file:
            executable_file.write("fake")
        instance_root = os.path.join(self.temp_dir, "instances")

        launch_path, junction_path = utils_cascadeur.create_isolated_launch_path(executable_path, instance_root)

        self.assertTrue(os.path.isfile(launch_path))
        self.assertTrue(utils_cascadeur.is_directory_link(junction_path))
        expected = True
        self.assertEqual(expected, utils_cascadeur.remove_isolated_launch_path(junction_path))
        self.assertFalse(os.path.lexists(junction_path))
        self.assertTrue(os.path.isfile(executable_path))

    def test_job_data_defaults_to_quick_mode(self):
        job_data = utils_cascadeur.build_job_data("run.py")

        expected = False
        self.assertEqual(expected, job_data["session_mode"])

    def test_ping_code_writes_process_id(self):
        ping_path = os.path.join(self.temp_dir, "ping.txt")

        exec(utils_cascadeur.build_ping_code(ping_path), {})

        expected = str(os.getpid())
        self.assertEqual(expected, utils_cascadeur.read_text_file(ping_path))

    def test_wait_for_file_returns_quickly_when_file_exists(self):
        file_path = os.path.join(self.temp_dir, "result.json")
        with open(file_path, "w", encoding="utf-8") as result_file:
            result_file.write("{}")

        result = utils_cascadeur.wait_for_file(file_path, 1)

        expected = True
        self.assertEqual(expected, result)

    def test_wait_for_file_times_out(self):
        result = utils_cascadeur.wait_for_file(os.path.join(self.temp_dir, "missing.json"), 0.2)

        expected = False
        self.assertEqual(expected, result)

    def test_wait_for_log_marker_reads_only_new_text(self):
        log_path = os.path.join(self.temp_dir, "cascadeur_log.log")
        with open(log_path, "w", encoding="utf-8") as log_file:
            log_file.write("License info updated\n")
        offset = utils_cascadeur.get_file_size(log_path)

        result = utils_cascadeur.wait_for_log_marker(log_path, offset, ("License info updated",), 0.2)

        expected = False
        self.assertEqual(expected, result)
        with open(log_path, "a", encoding="utf-8") as log_file:
            log_file.write("License info updated\n")
        expected = True
        self.assertEqual(expected, utils_cascadeur.wait_for_log_marker(log_path, offset, ("License info",), 1))

    def test_run_job_rejects_missing_executable(self):
        missing_path = os.path.join(self.temp_dir, "missing.exe")

        with self.assertRaises(RuntimeError):
            utils_cascadeur.run_cascadeur_job(missing_path, {})


class TestCascadeurRunner(unittest.TestCase):
    """Tests the runner outside Cascadeur."""

    def setUp(self):
        """Creates a temporary folder."""
        self.temp_dir = tempfile.mkdtemp(prefix="gt_test_cascadeur_job_")

    def tearDown(self):
        """Removes the temporary folder."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_default_bootstrap_runs_consolidated_module(self):
        """Checks that the default command runs this utility by path outside Cascadeur."""
        job_path = os.path.join(self.temp_dir, "job.json")
        result_path = os.path.join(self.temp_dir, "result.json")
        utils_cascadeur.write_json_file(job_path, {"result_path": result_path})
        command = utils_cascadeur.build_launch_command("cascadeur.exe", job_path)
        self.assertEqual(os.path.abspath(utils_cascadeur.__file__), utils_cascadeur.RUNNER_PATH)
        with mock.patch.dict(sys.modules, {"csc": None}):
            exec(command[-1], {})
        result = utils_cascadeur.read_json_file(result_path)
        self.assertEqual("failed", result["status"])
        self.assertIn("csc", result["error"])

    def test_run_job_writes_failed_result_without_csc(self):
        result_path = os.path.join(self.temp_dir, "result.json")
        log_path = os.path.join(self.temp_dir, "runner.log")
        job_path = os.path.join(self.temp_dir, "job.json")
        with open(job_path, "w", encoding="utf-8") as job_file:
            json.dump({"result_path": result_path, "log_path": log_path}, job_file)
        saved_csc = sys.modules.get("csc")
        sys.modules["csc"] = None
        try:
            result = utils_cascadeur.run_job(job_path)
        finally:
            if saved_csc is None:
                sys.modules.pop("csc", None)
            else:
                sys.modules["csc"] = saved_csc

        expected = "failed"
        self.assertEqual(expected, result["status"])
        self.assertIn("csc", result["error"])
        with open(result_path, "r", encoding="utf-8") as result_file:
            written_result = json.load(result_file)
        self.assertEqual(expected, written_result["status"])
        self.assertTrue(os.path.isfile(log_path))

    def test_run_job_handles_missing_job_file(self):
        result = utils_cascadeur.run_job(os.path.join(self.temp_dir, "missing.json"))

        expected = "failed"
        self.assertEqual(expected, result["status"])

    def test_get_extension_is_lowercase(self):
        result = utils_cascadeur.get_extension("C:/scenes/Hero.CASC")

        expected = ".casc"
        self.assertEqual(expected, result)

    def test_tee_writer_writes_to_log_and_stream(self):
        log_path = os.path.join(self.temp_dir, "tee.log")
        stream_path = os.path.join(self.temp_dir, "stream.log")
        with open(log_path, "w", encoding="utf-8") as log_file, open(
            stream_path, "w", encoding="utf-8"
        ) as stream_file:
            writer = utils_cascadeur.TeeWriter(log_file, stream_file)
            writer.write("hello\n")
            writer.flush()

        for file_path in (log_path, stream_path):
            with open(file_path, "r", encoding="utf-8") as written_file:
                expected = "hello\n"
                self.assertEqual(expected, written_file.read())


if __name__ == "__main__":
    unittest.main()
