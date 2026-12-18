import os
import sys
import json
import shutil
import tempfile
import unittest
from unittest import mock
from gt.core.metahuman import session_env

# Import Utility
tools_root_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
if tools_root_dir not in sys.path:
    sys.path.append(tools_root_dir)
from gt.core.metahuman import metahuman_constants as constants
from gt.core.metahuman import capability_report
from gt.core.metahuman import export_folder
from gt.core.metahuman import character_package
from gt.core.metahuman import package_install
from gt.core.metahuman import biped_mapping
from gt.core.metahuman import package_env
from gt.core.metahuman import landmarks
from gt.core.metahuman import assembly


def write_json(path, data):
    """Writes a JSON file, creating its folder.

    Args:
        path (str): File path.
        data (dict): Data.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as json_file:
        json.dump(data, json_file)


def touch(path):
    """Creates an empty file, creating its folder.

    Args:
        path (str): File path.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").close()


def build_fake_package(root_dir, maya_version="2025"):
    """Creates a minimal MetaHuman for Maya package layout.

    Args:
        root_dir (str): Package root.
        maya_version (str, optional): Supported Maya version.

    Returns:
        str: Package root.
    """
    write_json(os.path.join(root_dir, "plugin", "plugin_info.json"), {
        "Version": "1.0.0",
        "Supported": [f"maya-{maya_version}", "python-3.11.9"],
        "Packages": ["riglogic4_maya-2.0.0", "DNA-1.0.0"],
    })
    plugin_rel = f"riglogic4_maya/2.0.0/maya-{maya_version}/lib"
    write_json(os.path.join(root_dir, "env", f"win64-{maya_version}.json"), {
        "PATH": ["DNA/1.0.0/lib"],
        "PYTHONPATH": ["DNA/1.0.0/lib"],
        "MAYA_PLUG_IN_PATH": [plugin_rel],
        "ML_MODEL_ROOT": ["model/1.0.0"],
    })
    touch(os.path.join(root_dir, "lib", plugin_rel, "embeddedRL4.mll"))
    os.makedirs(os.path.join(root_dir, "lib", "DNA", "1.0.0", "lib"), exist_ok=True)
    os.makedirs(os.path.join(root_dir, "lib", "model", "1.0.0"), exist_ok=True)
    return root_dir


def build_fake_export(root_dir, with_manifest=True):
    """Creates a minimal DCC Export folder.

    Args:
        root_dir (str): Export folder.
        with_manifest (bool, optional): Write ExportManifest.json.

    Returns:
        str: Export folder.
    """
    touch(os.path.join(root_dir, "head.dna"))
    touch(os.path.join(root_dir, "body.dna"))
    os.makedirs(os.path.join(root_dir, "Maps"), exist_ok=True)
    if with_manifest:
        write_json(os.path.join(root_dir, "ExportManifest.json"), {
            "metaHumanName": "SampleCharacter",
            "exportEngineVersion": "5.8.4-12345+++UE5+Release-5.8",
            "exportedAt": "2026.01.01-10.00.00",
            "dna": {"head": "head.dna", "body": "body.dna"},
            "folders": {"maps": "Maps", "masks": "Masks"},
        })
    return root_dir


class TempDirTestCase(unittest.TestCase):
    """Creates a temporary folder per test."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_metahuman_test_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)


class TestPackageEnv(TempDirTestCase):
    def test_find_package_root_from_child_and_parent(self):
        package_root = build_fake_package(os.path.join(self.temp_dir, "MetaHumanForMaya"))
        expected = package_root
        self.assertEqual(expected, package_env.find_package_root(os.path.join(package_root, "lib")))
        self.assertEqual(expected, package_env.find_package_root(self.temp_dir))
        self.assertEqual(expected, package_env.find_package_root(os.path.join(package_root, "plugin",
                                                                              "plugin_info.json")))

    def test_find_package_root_missing(self):
        self.assertIsNone(package_env.find_package_root(self.temp_dir))
        self.assertIsNone(package_env.find_package_root(""))

    def test_read_env_paths_are_absolute(self):
        package_root = build_fake_package(os.path.join(self.temp_dir, "pkg"))
        env_paths = package_env.read_env_paths(package_root, "2025", platform_tag="win64")
        expected = os.path.normpath(os.path.join(package_root, "lib", "riglogic4_maya/2.0.0/maya-2025/lib"))
        self.assertEqual([expected], env_paths["MAYA_PLUG_IN_PATH"])
        self.assertEqual({}, package_env.read_env_paths(package_root, "2019", platform_tag="win64"))

    def test_check_package_ok(self):
        package_root = build_fake_package(os.path.join(self.temp_dir, "pkg"))
        checks = package_env.check_package(package_root, "2025", "3.11", platform_tag="win64")
        expected = ["ok"] * len(checks)
        self.assertEqual(expected, [check["status"] for check in checks])
        self.assertFalse(package_env.has_errors(checks))

    def test_check_package_unsupported_maya(self):
        package_root = build_fake_package(os.path.join(self.temp_dir, "pkg"))
        checks = package_env.check_package(package_root, "2023", "3.11", platform_tag="win64")
        statuses = {check["key"]: check["status"] for check in checks}
        self.assertEqual(constants.STATUS_ERROR, statuses["maya_version"])
        self.assertEqual(constants.STATUS_ERROR, statuses["env_file"])
        self.assertTrue(package_env.has_errors(checks))

    def test_check_package_zip_hint(self):
        checks = package_env.check_package(os.path.join(self.temp_dir, "download.zip"), "2025", "3.11")
        self.assertEqual(constants.STATUS_ERROR, checks[0]["status"])
        self.assertIn("zip", checks[0]["detail"])


class TestExportFolder(TempDirTestCase):
    def test_read_export_info(self):
        export_root = build_fake_export(os.path.join(self.temp_dir, "SampleCharacter"))
        info = export_folder.read_export_info(export_root)
        self.assertEqual("SampleCharacter", info["name"])
        self.assertEqual("5.8.4", info["engine_version"])
        self.assertEqual(os.path.join(export_root, "head.dna"), info["head_dna"])
        self.assertEqual([], export_folder.get_blocking_issues(info))

    def test_parent_folder_with_one_export(self):
        export_root = build_fake_export(os.path.join(self.temp_dir, "SampleCharacter"))
        self.assertEqual(export_root, export_folder.find_export_root(self.temp_dir))

    def test_missing_manifest_and_body(self):
        export_root = build_fake_export(os.path.join(self.temp_dir, "Old"), with_manifest=False)
        os.remove(os.path.join(export_root, "body.dna"))
        info = export_folder.read_export_info(export_root)
        self.assertEqual("Old", info["name"])
        self.assertEqual(["body.dna is missing."], export_folder.get_blocking_issues(info))
        self.assertTrue(any("ExportManifest" in issue for issue in info["issues"]))

    def test_no_export(self):
        info = export_folder.read_export_info(self.temp_dir)
        self.assertIsNone(info["root"])
        self.assertEqual(1, len(export_folder.get_blocking_issues(info)))

    def test_parse_engine_version(self):
        self.assertEqual("5.6", export_folder.parse_engine_version("5.6-1+++UE5"))
        self.assertEqual("", export_folder.parse_engine_version(""))


class TestCharacterPackage(TempDirTestCase):
    def test_sanitize_name(self):
        self.assertEqual("new_meta_human_character", character_package.sanitize_package_name("NewMetaHumanCharacter"))
        self.assertEqual("metahuman_character", character_package.sanitize_package_name(" "))

    def test_legacy_groom_status(self):
        """Corrects old groom reports in memory and preserves unrelated losses on disk."""
        manifest = character_package.create_manifest("Sample", "")
        manifest["report"] = [
            capability_report.make_row("Grooms (hair, brows, beard)", "lost", "Old description"),
            capability_report.make_row("Body", "lost", "Body option off"),
        ]
        character_package.write_manifest(self.temp_dir, manifest)
        rows = character_package.read_manifest(self.temp_dir)["report"]
        self.assertEqual(["not_exported", "lost"], [row["status"] for row in rows])
        self.assertEqual(capability_report.GROOMS_DETAIL, rows[0]["detail"])
        with open(character_package.get_manifest_path(self.temp_dir), encoding="utf-8") as stream:
            self.assertEqual("lost", json.load(stream)["report"][0]["status"])

    def test_manifest_round_trip_and_part_issues(self):
        package_dir = os.path.join(self.temp_dir, "metahuman", "sample")
        manifest = character_package.create_manifest("Sample", "C:/exports/sample", "5.8.4", "MH.6")
        character_package.write_manifest(package_dir, manifest)
        result = character_package.read_manifest(package_dir)
        self.assertEqual("Sample", result["name"])
        self.assertEqual(1, len(character_package.get_package_issues(package_dir, constants.PART_FACE)))
        result["parts"][constants.PART_FACE] = {"joint_count": 10}
        character_package.write_manifest(package_dir, result)
        self.assertEqual(2, len(character_package.get_package_issues(package_dir, constants.PART_FACE)))
        touch(os.path.join(package_dir, constants.PACKAGE_HEAD_DNA))
        touch(os.path.join(package_dir, constants.PACKAGE_FACE_SCENE))
        self.assertEqual([], character_package.get_package_issues(package_dir, constants.PART_FACE))
        manifest_path = character_package.get_manifest_path(package_dir)
        self.assertEqual([], character_package.get_package_issues(manifest_path, constants.PART_FACE))
        self.assertEqual(1, len(character_package.get_package_issues(package_dir, constants.PART_BODY)))

    def test_copy_export_sources_keeps_export(self):
        export_root = build_fake_export(os.path.join(self.temp_dir, "export"))
        info = export_folder.read_export_info(export_root)
        package_dir = os.path.join(self.temp_dir, "package")
        copies = character_package.copy_export_sources(info, package_dir)
        self.assertTrue(os.path.isfile(copies["head_dna"]))
        self.assertTrue(os.path.isfile(copies["body_dna"]))
        self.assertTrue(os.path.isfile(copies["source_body_dna"]))
        self.assertTrue(os.path.isfile(copies["export_manifest"]))
        expected = sorted(["ExportManifest.json", "Maps", "body.dna", "head.dna"])
        self.assertEqual(expected, sorted(os.listdir(export_root)))

    def test_relative_path(self):
        inside = os.path.join(self.temp_dir, "metahuman", "a")
        self.assertEqual("metahuman/a", character_package.build_relative_path(inside, self.temp_dir))

    def test_package_issues_empty_path(self):
        self.assertEqual(1, len(character_package.get_package_issues("")))

    def test_suggest_package_dir(self):
        expected = os.path.join(self.temp_dir, "metahuman", "sample_character")
        self.assertEqual(expected, character_package.suggest_package_dir(self.temp_dir, "SampleCharacter"))


class TestCapabilityReport(unittest.TestCase):
    def test_face_only_report(self):
        manifest = character_package.create_manifest("Sample", "", "5.8", "MH.6")
        manifest["parts"] = {constants.PART_FACE: {"control_count": 178, "joint_count": 870}}
        rows = capability_report.build_report(manifest)
        counts = capability_report.count_statuses(rows)
        self.assertEqual(0, counts[capability_report.STATUS_CHANGED])
        self.assertEqual("Face", rows[0]["group"])
        self.assertIn("178", rows[0]["detail"])
        body_rows = [row for row in rows if row["group"] == "Body"]
        self.assertEqual([capability_report.STATUS_LOST], [row["status"] for row in body_rows])

    def test_custom_mesh_and_body_report(self):
        manifest = character_package.create_manifest("Sample", "", mode=constants.MODE_CUSTOM_MESH)
        manifest["parts"] = {constants.PART_FACE: {"joint_count": 870}, constants.PART_BODY: {"joint_count": 342}}
        manifest["fit"] = {"landmark_count": 35, "mean_error": 0.05, "max_error": 0.5, "target_meshes": ["body"]}
        rows = capability_report.build_report(manifest)
        counts = capability_report.count_statuses(rows)
        self.assertEqual(4, counts[capability_report.STATUS_CHANGED])
        self.assertEqual({"Face", "Body", "General"}, {row["group"] for row in rows})
        self.assertIn("kept", capability_report.build_summary_text(rows))
        self.assertEqual("Changed", capability_report.STATUS_LABELS[capability_report.STATUS_CHANGED])

    def test_grooms_excluded_from_loss_count(self):
        """Counts the unavailable DCC export feature separately from actual losses."""
        rows = capability_report.build_report(character_package.create_manifest("Sample", ""))
        grooms = [row for row in rows if row["item"] == "Grooms (hair, brows, beard)"]
        self.assertEqual(["not_exported"], [row["status"] for row in grooms])
        self.assertEqual("Not Exported", capability_report.STATUS_LABELS[grooms[0]["status"]])
        self.assertEqual("0 kept, 0 changed, 0 lost, 1 not exported", capability_report.build_summary_text(grooms))

    def test_wrinkle_map_rows(self):
        group = "Face"
        lost = capability_report.describe_wrinkle_maps({"textures": False}, {}, group)
        dx11 = capability_report.describe_wrinkle_maps({"textures": True}, {}, group)
        standard = capability_report.describe_wrinkle_maps(
            {"textures": True, "standard_wrinkles": True},
            {"standard_shaders": {"converted": 4, "wrinkle_maps": 6, "arnold": True, "error": ""}}, group)
        failed = capability_report.describe_wrinkle_maps(
            {"textures": True, "standard_wrinkles": True}, {"standard_shaders": {"error": "boom"}}, group)
        self.assertEqual(capability_report.STATUS_LOST, lost["status"])
        self.assertEqual(capability_report.STATUS_CHANGED, dx11["status"])
        self.assertEqual(capability_report.STATUS_KEPT, standard["status"])
        self.assertEqual(capability_report.STATUS_CHANGED, failed["status"])
        self.assertIn("boom", failed["detail"])


class TestPackageEnvDescriptions(TempDirTestCase):
    def test_missing_bin_folder_is_optional(self):
        required_dir = os.path.join(self.temp_dir, "lib", "missing")
        optional_dir = os.path.join(self.temp_dir, "packaging", "bin")
        env_paths = {"PATH": [optional_dir], "PYTHONPATH": [required_dir]}
        missing_required, missing_optional = package_env.get_missing_env_paths(env_paths)
        self.assertEqual([required_dir], missing_required)
        self.assertEqual([optional_dir], missing_optional)

    def test_describe_env_paths_lists_plugins(self):
        package_root = build_fake_package(os.path.join(self.temp_dir, "pkg"))
        env_paths = package_env.read_env_paths(package_root, "2025", platform_tag="win64")
        sections = package_env.describe_env_paths(package_root, env_paths)
        variables = [section["variable"] for section in sections]
        self.assertIn("MAYA_PLUG_IN_PATH", variables)
        text = package_env.build_env_description_text(package_root, env_paths)
        self.assertIn("riglogic4_maya", text)


class TestPackageInstall(TempDirTestCase):
    def test_managed_dirs(self):
        expected = os.path.join(self.temp_dir, "external", f"{constants.PACKAGE_NAME}_1.3.3")
        result = package_install.get_managed_package_dir("1.3.3", base_dir=self.temp_dir)
        self.assertEqual(expected, result)
        self.assertTrue(package_install.is_managed_package(os.path.join(result, "x"), base_dir=self.temp_dir))
        self.assertFalse(package_install.is_managed_package(self.temp_dir, base_dir=self.temp_dir))

    def test_safe_member_paths(self):
        self.assertTrue(package_install.is_safe_member_path("lib/a.dll"))
        self.assertFalse(package_install.is_safe_member_path("../a.dll"))
        self.assertFalse(package_install.is_safe_member_path("/a.dll"))
        self.assertFalse(package_install.is_safe_member_path("C:/a.dll"))
        self.assertFalse(package_install.is_safe_member_path(""))

    def test_install_from_zip_and_skip_existing(self):
        import zipfile

        source_root = build_fake_package(os.path.join(self.temp_dir, "download", "MetaHumanForMaya"))
        zip_path = os.path.join(self.temp_dir, "download.zip")
        with zipfile.ZipFile(zip_path, "w") as zip_file:
            for folder_path, _, file_names in os.walk(source_root):
                for file_name in file_names:
                    file_path = os.path.join(folder_path, file_name)
                    zip_file.write(file_path, os.path.relpath(file_path, os.path.dirname(source_root)))
        base_dir = os.path.join(self.temp_dir, "gt-tools")
        job = package_install.PackageInstallJob(zip_path, base_dir=base_dir)
        job.run()
        self.assertEqual("", job.error)
        self.assertTrue(package_install.is_managed_package(job.package_root, base_dir=base_dir))
        self.assertEqual(job.total_count, job.done_count)
        self.assertEqual([("1.0.0", job.package_root)], package_install.find_managed_packages(base_dir=base_dir))
        second_job = package_install.PackageInstallJob(source_root, base_dir=base_dir)
        second_job.run()
        self.assertTrue(second_job.skipped)
        self.assertEqual(job.package_root, second_job.package_root)

    def test_cache_preference_and_reinstall(self):
        """Prefers a cached version to its original download and supports reinstalling it."""
        source = build_fake_package(os.path.join(self.temp_dir, "download"))
        prefs = mock.Mock()
        prefs.get_string.return_value = source
        with mock.patch.object(package_install, "get_gt_tools_dir", return_value=self.temp_dir), mock.patch.object(
            session_env, "_get_prefs", return_value=prefs
        ):
            job = package_install.PackageInstallJob(source)
            job.run()
            self.assertEqual("", job.error)
            self.assertEqual(job.package_root, session_env.get_saved_package_dir())
            self.assertEqual(0, package_install.remove_managed_package(job.package_root))
            self.assertFalse(os.path.exists(job.package_root))
            self.assertEqual(source, package_env.find_package_root(source))
            reinstall = package_install.PackageInstallJob(source)
            reinstall.run()
            self.assertEqual("", reinstall.error)
            self.assertFalse(reinstall.skipped)
            self.assertEqual(job.package_root, reinstall.package_root)

    def test_update_keeps_previous_version_available(self):
        """Selects the newest cache over an older download and removes only the chosen version."""
        prefs = mock.Mock()
        with mock.patch.object(package_install, "get_gt_tools_dir", return_value=self.temp_dir), mock.patch.object(
            session_env, "_get_prefs", return_value=prefs
        ):
            copies = []
            for version in ("1.9.0", "1.10.0"):
                source = build_fake_package(os.path.join(self.temp_dir, version))
                write_json(os.path.join(source, constants.PACKAGE_INFO_FILE), {"Version": version})
                job = package_install.PackageInstallJob(source)
                job.run()
                self.assertEqual("", job.error)
                copies.append(job.package_root)
            prefs.get_string.return_value = os.path.join(self.temp_dir, "1.9.0")
            self.assertEqual(copies[1], session_env.get_saved_package_dir())
            self.assertEqual(0, package_install.remove_managed_package(copies[1]))
            self.assertEqual(copies[0], session_env.get_saved_package_dir())

    def test_cleanup_only_removes_pending_cache_copies(self):
        """Retries a locked copy without touching unrelated folders in the external directory."""
        external = package_install.get_external_dir(self.temp_dir)
        other = build_fake_package(os.path.join(external, "other.removing"))
        backup = build_fake_package(os.path.join(external, "MetaHumanForMaya_backup"))
        for folder in (other, backup, self.temp_dir):
            with self.assertRaises(ValueError):
                package_install.remove_managed_package(folder, self.temp_dir)
        source = build_fake_package(os.path.join(self.temp_dir, "download"))
        job = package_install.PackageInstallJob(source, base_dir=self.temp_dir)
        job.run()
        self.assertEqual("", job.error)
        with mock.patch.object(package_install, "_delete_folder", return_value=1):
            self.assertEqual(1, package_install.remove_managed_package(job.package_root, self.temp_dir))
        self.assertEqual([], package_install.find_managed_packages(self.temp_dir))
        self.assertEqual(0, package_install.purge_removed_packages(self.temp_dir))
        self.assertEqual({os.path.basename(other), os.path.basename(backup)}, set(os.listdir(external)))

    def test_invalid_cache_version(self):
        """Rejects package metadata that would place the copy outside its version folder."""
        with self.assertRaises(ValueError):
            package_install.get_managed_package_dir("../../other", self.temp_dir)

    def test_is_trusted_path(self):
        trusted = [os.path.join(self.temp_dir, "external")]
        self.assertTrue(package_install.is_trusted_path(os.path.join(trusted[0], "pkg"), trusted_paths=trusted))
        self.assertFalse(package_install.is_trusted_path(self.temp_dir, trusted_paths=trusted))


class TestBipedMapping(unittest.TestCase):
    def build_positions(self):
        """Builds a fake MetaHuman skeleton with every mapped joint.

        Returns:
            dict: Joint name to position.
        """
        positions = {}
        for index, joint_name in enumerate(biped_mapping.CENTER_JOINTS.values()):
            positions[joint_name] = [0.0, 10.0 * index + 10.0, 0.0]
        for side, offset in ((biped_mapping.SIDE_LEFT, 1.0), (biped_mapping.SIDE_RIGHT, -1.0)):
            for index, base_name in enumerate(biped_mapping.SIDE_JOINTS.values()):
                positions[biped_mapping.get_side_joint(base_name, side)] = [offset * (index + 1), 5.0, float(index)]
        return positions

    def test_compute_guides(self):
        positions = self.build_positions()
        guides, missing = biped_mapping.compute_guide_positions(positions)
        self.assertEqual([], missing)
        self.assertEqual(positions["pelvis"], guides[("C", "hips")])
        self.assertEqual(positions["upperarm_l"], guides[("L", "upperArm")])
        self.assertIn(("C", "headEnd"), guides)
        self.assertIn(("R", "indexEnd"), guides)
        self.assertEqual(0.0, guides[("L", "heel")][1])
        self.assertNotIn(("C", "jaw"), guides)

    def test_toe_guide_in_front_of_ball(self):
        positions = {"foot_l": [10.0, 8.0, 0.0], "ball_l": [10.0, 1.0, 12.0]}
        guides, _ = biped_mapping.compute_guide_positions(positions)
        expected_z = 12.0 + 12.0 * biped_mapping.TOE_OFFSET_RATIO
        self.assertAlmostEqual(expected_z, guides[("L", "toe")][2])

    def test_shape_scale_code(self):
        code = biped_mapping.build_adjustments_code(
            {"C_neck02_CTRL": 0.5}, {"L_fingers_CTRL.curl": 1}, {"L_clavicle_CTRL": ["start_jnt", "end_jnt", 0.5]})
        compile(code, "adjustments", "exec")
        self.assertIn('"C_neck02_CTRL": 0.5', code)
        self.assertIn('"L_fingers_CTRL.curl": 1.0', code)
        self.assertIn('"L_clavicle_CTRL": ["start_jnt", "end_jnt", 0.5]', code)

    def test_thumb_back_faces_away_from_palm_target(self):
        back = biped_mapping.get_thumb_back_normal([0, 0, 0], [0, 0, 1], [5, 0, 1], [0, 1, 0])
        self.assertLess(back[0], 0.0)  # Pad faces the palm target (+X), so the back faces -X.
        self.assertAlmostEqual(0.0, back[2])  # Perpendicular to the thumb direction.

    def test_missing_joints(self):
        positions = self.build_positions()
        del positions["hand_r"]
        guides, missing = biped_mapping.compute_guide_positions(positions)
        self.assertEqual(["hand_r"], missing)
        self.assertNotIn(("R", "hand"), guides)

    def test_driven_joints_order(self):
        pairs = biped_mapping.get_driven_joints()
        self.assertEqual(("root", ("C", "root")), pairs[0])
        self.assertEqual(len(pairs), len({joint_name for joint_name, _ in pairs}))

    def test_frame_to_euler_round_trip(self):
        import math

        frame = biped_mapping.build_frame([0.64, -0.45, 0.62], [0.3, 0.9, 0.1])
        rotate_x, rotate_y, rotate_z = [math.radians(value) for value in biped_mapping.frame_to_euler_xyz(*frame)]
        cos_x, sin_x = math.cos(rotate_x), math.sin(rotate_x)
        cos_y, sin_y = math.cos(rotate_y), math.sin(rotate_y)
        cos_z, sin_z = math.cos(rotate_z), math.sin(rotate_z)
        expected_x_axis = [cos_y * cos_z, cos_y * sin_z, -sin_y]
        for expected, result in zip(expected_x_axis, frame[0]):
            self.assertAlmostEqual(expected, result, places=6)
        self.assertAlmostEqual(sin_x * cos_y, frame[1][2], places=6)
        self.assertAlmostEqual(cos_x * cos_y, frame[2][2], places=6)

    def test_guide_rotations_follow_hand(self):
        positions = {"hand_l": [40.0, 100.0, 0.0]}
        for finger, depth in (("index", 3.0), ("middle", 1.0), ("ring", -1.0), ("pinky", -3.0)):
            positions[f"{finger}_metacarpal_l"] = [44.0, 96.0, depth]
            for index in range(1, 4):
                positions[f"{finger}_0{index}_l"] = [47.0 + index * 3.0, 93.0 - index * 3.0, depth]
        rotations = biped_mapping.compute_guide_rotations(positions)
        self.assertNotIn(("R", "hand"), rotations)
        self.assertIn(("L", "indexEnd"), rotations)
        self.assertAlmostEqual(-45.0, rotations[("L", "hand")][2], places=1)
        self.assertNotIn(("L", "thumb01"), rotations)

    def test_side_and_project_path(self):
        self.assertEqual("L", biped_mapping.get_side_from_class_name("ModuleBipedArmLeft"))
        self.assertEqual("C", biped_mapping.get_side_from_class_name("ModuleSpine"))
        project_dir = os.path.join("C:/", "projects", "rig")
        inside = os.path.join(project_dir, "metahuman", "sample")
        self.assertEqual("{project-dir}/metahuman/sample", biped_mapping.build_project_path_value(inside, project_dir))
        outside = os.path.join("C:/", "other", "sample")
        self.assertEqual("C:/other/sample", biped_mapping.build_project_path_value(outside, project_dir))


class TestLandmarks(unittest.TestCase):
    def test_keys_unique_and_mirrors_valid(self):
        keys = landmarks.get_landmark_keys()
        self.assertEqual(len(keys), len(set(keys)))
        for landmark in landmarks.LANDMARKS:
            if landmark["mirror"]:
                mirror = landmarks.get_landmark(landmark["mirror"])
                self.assertIsNotNone(mirror)
                self.assertEqual(landmark["key"], mirror["mirror"])

    def test_mirror_point(self):
        self.assertEqual([-1.0, 2.0, 3.0], landmarks.mirror_point([1.0, 2.0, 3.0]))


class TestLodJoints(unittest.TestCase):
    def test_lod_joint_names_keep_parents(self):
        from gt.core.metahuman import dna_info

        names = ["spine", "head", "FACIAL_C_FacialRoot", "FACIAL_brow", "FACIAL_brow_tip", "FACIAL_lip"]
        parents = [0, 0, 1, 2, 3, 2]
        result = dna_info.get_lod_joint_names(names, parents, [4, 1], "FACIAL_C_FacialRoot")
        self.assertEqual({"FACIAL_C_FacialRoot", "FACIAL_brow", "FACIAL_brow_tip"}, result)

    def test_lod_joint_names_missing_root(self):
        from gt.core.metahuman import dna_info

        self.assertEqual(set(), dna_info.get_lod_joint_names(["spine"], [-1], [0], "FACIAL_C_FacialRoot"))


class TestWrinkleMaps(unittest.TestCase):
    SHADER_SNIPPET = """
        float maskChannelVal_00 = maskChannel_00.Sample(SamplerAnisoWrap, blendUV).r;
        float maskChannelVal_15 = maskChannel_15.Sample(SamplerAnisoWrap, blendUV).a;
        float3 animColorDelta_00 = (pow(animColorMap_00.Sample(SamplerAnisoWrap, blendUV).xyz, gamma)) - diffuse;
        NormalMap.xy += animNormalDelta_00 * maskWeight_18 * maskChannelVal_00
                      + animNormalDelta_01 * maskWeight_03 * maskChannelVal_15;
        diffuse.rgb += animColorDelta_00 * maskWeight_16 * maskChannelVal_00
                     + animColorDelta_00 * maskWeight_20 * maskChannelVal_15;
    """

    def test_parse_terms(self):
        from gt.core.metahuman import wrinkle_maps

        terms = wrinkle_maps.parse_wrinkle_terms(self.SHADER_SNIPPET)
        self.assertEqual({0: [(16, 0), (20, 15)]}, terms["color"])
        self.assertEqual({0: [(18, 0)], 1: [(3, 15)]}, terms["normal"])
        self.assertEqual({0: (0, "r"), 15: (15, "a")}, terms["channels"])
        self.assertEqual(4, wrinkle_maps.count_terms(terms))

    def test_group_in_threes(self):
        from gt.core.metahuman import wrinkle_maps

        self.assertEqual([[1, 2, 3], [4]], wrinkle_maps.group_in_threes([1, 2, 3, 4]))
        self.assertEqual({}, wrinkle_maps.parse_wrinkle_terms("")["color"])

    def test_build_request_needs_textures(self):
        request = assembly.build_request("head.dna", "body.dna", "maps", {}, standard_wrinkle_maps=True)
        self.assertFalse(request["standard_wrinkle_maps"])
        request = assembly.build_request("head.dna", "body.dna", "maps", {}, import_textures=True,
                                         standard_wrinkle_maps=True)
        self.assertTrue(request["standard_wrinkle_maps"])

    def test_landmark_file_round_trip(self):
        data = landmarks.build_landmark_file_data(["head_geo"], {"nose_tip": {"position": [0, 1, 2], "state": 2}})
        file_data = json.loads(json.dumps(data))
        file_data["landmarks"]["unknown_key"] = {"position": [0, 0, 0], "state": 2}
        file_data["landmarks"]["chin"] = {"position": [0, 0], "state": 2}
        target_meshes, landmark_data = landmarks.parse_landmark_file_data(file_data)
        self.assertEqual(["head_geo"], target_meshes)
        self.assertEqual({"nose_tip": {"position": [0.0, 1.0, 2.0], "state": 2}}, landmark_data)

    def test_landmark_file_without_landmarks(self):
        with self.assertRaises(ValueError):
            landmarks.parse_landmark_file_data({"landmarks": {"unknown_key": {"position": [0, 0, 0]}}})
        with self.assertRaises(ValueError):
            landmarks.parse_landmark_file_data([])


class TestAssemblyOutput(unittest.TestCase):
    def test_parse_output_line(self):
        self.assertEqual(("step", "Saving"), assembly.parse_output_line("GT_ASSEMBLY_STEP:Saving\n"))
        kind, value = assembly.parse_output_line('GT_ASSEMBLY_RESULT:{"success": true}')
        self.assertEqual("result", kind)
        self.assertTrue(value["success"])
        self.assertEqual(("log", "hello"), assembly.parse_output_line("hello"))

    def test_build_request(self):
        request = assembly.build_request("h.dna", "b.dna", "maps", {"face": "face_rig.mb", "body": "body_rig.mb"})
        self.assertTrue(os.path.isdir(os.path.join(request["gt_root"], "gt")))
        self.assertFalse(request["keep_lods"])
        self.assertEqual("body_rig.mb", request["parts"]["body"])


try:
    import numpy
except ImportError:
    numpy = None


@unittest.skipIf(numpy is None, "numpy not available")
class TestFitMath(unittest.TestCase):
    def setUp(self):
        from gt.core.metahuman import fit_math

        self.fit_math = fit_math
        random_state = numpy.random.RandomState(7)
        self.source = random_state.uniform(-10, 10, size=(30, 3))

    def test_similarity_recovers_transform(self):
        angle = numpy.radians(20)
        rotation = numpy.array([[numpy.cos(angle), -numpy.sin(angle), 0], [numpy.sin(angle), numpy.cos(angle), 0],
                                [0, 0, 1]])
        target = 1.3 * self.source @ rotation.T + numpy.array([1.0, 2.0, 3.0])
        scale, solved_rotation, translation = self.fit_math.solve_similarity(self.source, target)
        self.assertAlmostEqual(1.3, scale, places=6)
        numpy.testing.assert_allclose(rotation, solved_rotation, atol=1e-6)
        numpy.testing.assert_allclose([1.0, 2.0, 3.0], translation, atol=1e-6)

    def test_fit_hits_landmarks(self):
        target = self.source * [1.2, 0.9, 1.0] + numpy.sin(self.source)
        fit = self.fit_math.solve_fit(self.source, target)
        numpy.testing.assert_allclose(target, self.fit_math.evaluate_fit(fit, self.source), atol=1e-6)

    def test_world_and_local_translations_round_trip(self):
        local_translations = [[0, 0, 0], [1, 2, 0], [0, 3, 1], [2, 0, 0]]
        local_rotations = [[0, 0, 30], [10, 0, 0], [0, 45, 0], [0, 0, 0]]
        parents = [-1, 0, 1, 1]
        positions, rotations = self.fit_math.compute_world_transforms(local_translations, local_rotations, parents)
        result = self.fit_math.compute_local_translations(positions, rotations, parents)
        numpy.testing.assert_allclose(local_translations, result, atol=1e-9)

    def test_smooth_offsets_averages(self):
        offsets = numpy.array([[0.0, 0, 0], [3.0, 0, 0], [0.0, 0, 0]])
        neighbor_indices = numpy.array([1, 0, 2, 1])
        neighbor_offsets = numpy.array([0, 1, 3, 4])
        smoothed = self.fit_math.smooth_offsets(offsets, neighbor_indices, neighbor_offsets, iterations=1,
                                                strength=1.0)
        numpy.testing.assert_allclose([[3.0, 0, 0], [0.0, 0, 0], [3.0, 0, 0]], smoothed)

    def test_predict_points_with_few_landmarks(self):
        target = self.source * 1.1 + 5.0
        predicted = self.fit_math.predict_points(self.source[:4], target[:4], self.source[4:8])
        numpy.testing.assert_allclose(target[4:8], predicted, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
