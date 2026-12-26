import itertools
import importlib.util
from unittest.mock import patch
import json
import os
from pathlib import Path
import tempfile
import sys
import unittest

from support import ROOT, run
sys.path.insert(0, str(ROOT / "scripts"))
from build_config import read_env, write_env


def build_options(args):
    return dict(args[index + 1].split("=", 1) for index, arg in enumerate(args) if arg == "--build-arg")


class BuildOrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="android-fake-docker-")
        self.addCleanup(self.temp.cleanup)
        self.log = Path(self.temp.name) / "commands.jsonl"
        self.env_log = Path(self.temp.name) / "environment.jsonl"
        self.config_path = Path(self.temp.name) / "config with spaces" / "build.env"
        self.env = os.environ.copy()
        for key in ("DOCKER_USERNAME", "BASE_SYSTEM", "BASE_VERSION", "DESKTOP_TYPE", "OPENJDK_VERSION", "JDK_PROVIDER", "IMAGE_REF"):
            self.env.pop(key, None)
        self.env.update(PATH=str(ROOT / "tests/fake-bin") + os.pathsep + self.env["PATH"], FAKE_DOCKER_LOG=str(self.log), FAKE_DOCKER_ENV_LOG=str(self.env_log), IMAGE_TAG_TIME="20261030182842")

    def build(self, *args, check=True):
        return run([sys.executable, ROOT / "scripts/build-image.py", "--config", self.config_path, *args], env=self.env, check=check)

    def commands(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_desktop_staging_preserves_nested_build_helpers(self):
        spec = importlib.util.spec_from_file_location("android_build_entry", ROOT / "scripts/build-image.py")
        entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(entry)
        staged_root = Path(self.temp.name) / "staging-source"
        source = staged_root / "external/desktop-in-docker"
        for relative in ("scripts/build-image.sh", "docker/build/helper.sh", "build/generated.txt", ".env"):
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture")
        config = entry.resolve_config(entry.argument_parser().parse_args([]), {}, {})

        def inspect_stage(args, *, cwd):
            self.assertTrue((cwd / "docker/build/helper.sh").is_file())
            self.assertFalse((cwd / "build").exists())
            self.assertNotEqual((cwd / ".env").read_text(), "fixture")

        with patch.object(entry, "ROOT", staged_root), patch.object(entry, "run", side_effect=inspect_stage):
            entry.build_desktop(config, False)

    def test_bookworm_qt_fix_is_scoped_to_temporary_lxqt_recipe(self):
        from build_config import argument_parser, resolve_config

        spec = importlib.util.spec_from_file_location("android_build", ROOT / "scripts/build-image.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.ROOT = Path(self.temp.name)
        child = module.ROOT / "external/desktop-in-docker"
        (child / "scripts").mkdir(parents=True)
        (child / "scripts/build-image.sh").touch()
        relative = Path("docker/dockerfiles/x11/lxqt/debian.Dockerfile")
        recipe = child / relative
        recipe.parent.mkdir(parents=True)
        recipe.write_text("RUN apt-get install qt6-svg-plugins")
        for version, desktop, package in (("bookworm", "lxqt", "libqt5svg5"),
                                          ("trixie", "lxqt", "qt6-svg-plugins"),
                                          ("bookworm", "xfce", "qt6-svg-plugins")):
            args = argument_parser().parse_args(["-s", "debian", "-v", version, "-d", desktop])
            with patch.object(module, "run") as build:
                staged = []
                build.side_effect = lambda args, cwd: staged.append((cwd / relative).read_text())
                module.build_desktop(resolve_config(args, {}, {}), False)
                self.assertEqual(staged, ["RUN apt-get install " + package])
                self.assertEqual(recipe.read_text(), "RUN apt-get install qt6-svg-plugins")

    def test_build_matrix_forwards_selected_options(self):
        users = {"debian": "debian", "ubuntu": "ubuntu", "fedora": "user"}
        for system, provider, mirror in itertools.product(users, ("openjdk", "temurin"), ("--cn-mirror", "--no-cn-mirror")):
            with self.subTest(system=system, provider=provider, mirror=mirror):
                if system == "fedora" and provider == "temurin" and mirror == "--cn-mirror":
                    before = self.commands()
                    result = self.build("-b", mirror, "--jdk-provider", provider, "-s", system, check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("--no-cn-mirror", result.stdout)
                    self.assertEqual(self.commands(), before)
                    continue
                self.build("-b", mirror, "-z", "UTC", "--jdk-provider", provider, "-s", system)
                args = next(args for args in reversed(self.commands()) if args[:2] == ["docker", "build"] and args[args.index("-f") + 1] == "docker/Dockerfile")
                options = build_options(args)
                self.assertEqual(options["USERNAME"], users[system])
                self.assertEqual(options["JDK_PROVIDER"], provider)
                self.assertEqual(options["OPENJDK_VERSION"], "21")
                self.assertEqual(options["TOOL_SOURCE"], "china" if mirror == "--cn-mirror" else "default")
                self.assertGreaterEqual(args.count("-t"), 2)

    def test_publish_builds_dependencies_before_multi_arch_image(self):
        self.build("-P", "--namespace", "example", "--no-cn-mirror", "-z", "UTC")
        built = set()
        published = False
        for args in self.commands():
            self.assertNotEqual(args[0], "devcontainer")
            if args[:2] != ["docker", "build"] and args[:3] != ["docker", "buildx", "build"]:
                continue
            mode = "publish" if "--push" in args else "local"
            options = build_options(args)
            for key in ("BASE_IMAGE", "DESKTOP_BASE_IMAGE"):
                if key in options:
                    self.assertIn((mode, options[key]), built)
            if args[args.index("-f") + 1] == "docker/Dockerfile":
                self.assertEqual(args[:3], ["docker", "buildx", "build"])
                self.assertIn("--push", args)
                self.assertEqual(args[args.index("--platform") + 1], "linux/amd64,linux/arm64")
                published = True
            built.update((mode, args[index + 1]) for index, arg in enumerate(args) if arg == "-t")
        self.assertTrue(published)

    def test_start_uses_kvm_compose_and_reports_endpoints(self):
        result = self.build("-b", "-S", "--no-cn-mirror", "-z", "UTC")
        self.assertIn("ADB: adb connect localhost:15555", result.stdout)
        self.assertIn("Web VNC: http://localhost:16080/vnc.html", result.stdout)
        self.assertTrue(any("docker/compose/docker-compose.kvm.yml" in args and "up" in args for args in self.commands()))

    def test_compose_starts_the_exact_reference_just_built(self):
        for namespace in ("", "example"):
            with self.subTest(namespace=namespace):
                self.build("-b", "-S", "--namespace", namespace, "--no-cn-mirror", "-z", "UTC")
                build = next(args for args in reversed(self.commands()) if args[:2] == ["docker", "build"] and "docker/Dockerfile" in args)
                tags = [build[index + 1] for index, arg in enumerate(build) if arg == "-t"]
                environment = json.loads(self.env_log.read_text().splitlines()[-1])
                self.assertIn(environment["IMAGE_REF"], tags)
                expected = (namespace + "/" if namespace else "") + "android-in-docker:"
                self.assertTrue(environment["IMAGE_REF"].startswith(expected))

    def test_interactive_configuration_is_used_by_a_later_build(self):
        run([sys.executable, ROOT / "scripts/build-image.py", "--config", self.config_path,
             "-c", "--namespace", "example", "-z", "UTC"], env=self.env, input="25\nliteral $password\n\n")
        self.build("-b", "--no-cn-mirror", "-z", "UTC")
        args = next(args for args in reversed(self.commands()) if args[:2] == ["docker", "build"] and "docker/Dockerfile" in args)
        self.assertEqual(build_options(args)["OPENJDK_VERSION"], "25")
        self.assertEqual(read_env(self.config_path)["VNC_PASSWD"], "literal $password")

    def test_invalid_interactive_recipe_preserves_existing_file_and_skips_build(self):
        write_env(self.config_path, {"IMAGE_REF": "example/android:existing", "VNC_PASSWD": "keep-me"})
        original = self.config_path.read_bytes()
        result = run([sys.executable, ROOT / "scripts/build-image.py", "--config", self.config_path,
                      "-c", "-b", "-s", "fedora", "-v", "44", "-j", "25"],
                     env=self.env, input="21\n\n\n", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Fedora 44 does not ship", result.stdout)
        self.assertEqual(self.config_path.read_bytes(), original)
        self.assertEqual(self.commands(), [])

    def test_trixie_removed_openjdk_versions_stop_before_docker_and_preserve_configuration(self):
        write_env(self.config_path, {"IMAGE_REF": "example/android:existing", "VNC_PASSWD": "keep-me"})
        original = self.config_path.read_bytes()
        for operation in ("-b", "-P"):
            for jdk in ("8", "11", "17"):
                for mirror in ("--cn-mirror", "--no-cn-mirror"):
                    with self.subTest(operation=operation, jdk=jdk, mirror=mirror):
                        result = self.build(operation, "--namespace", "example", "-s", "debian", "-v", "trixie", "-j", jdk, mirror, check=False)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("Android SDK" if jdk != "17" else "Debian trixie does not ship OpenJDK 17", result.stdout)
                        if jdk == "17":
                            self.assertIn("--jdk-provider temurin", result.stdout)
                        else:
                            self.assertNotIn("--jdk-provider temurin", result.stdout)
                        self.assertEqual(self.config_path.read_bytes(), original)
                        self.assertEqual(self.commands(), [])

    def test_trixie_interactive_removed_jdk_stops_before_persistence(self):
        write_env(self.config_path, {"IMAGE_REF": "example/android:existing"})
        original = self.config_path.read_bytes()
        result = run([sys.executable, ROOT / "scripts/build-image.py", "--config", self.config_path,
                      "-c", "-b", "-s", "debian", "-v", "trixie"],
                     env=self.env, input="17\n\n\n", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Debian trixie does not ship OpenJDK 17", result.stdout)
        self.assertEqual(self.config_path.read_bytes(), original)
        self.assertEqual(self.commands(), [])

    def test_invalid_interactive_namespace_is_rejected_before_persistence(self):
        result = run([sys.executable, ROOT / "scripts/build-image.py", "--config", self.config_path, "-c"],
                     env=self.env, input="21\n\nUpperCase\n", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.config_path.exists())
        self.assertEqual(self.commands(), [])

    def test_runtime_commands_ignore_unavailable_build_recipe(self):
        for operation in ("-S", "-T"):
            with self.subTest(operation=operation):
                write_env(self.config_path, {"IMAGE_REF": "example/android:existing", "CONTAINER_HOME": "/home/user",
                                            "BASE_SYSTEM": "fedora", "BASE_VERSION": "44", "OPENJDK_VERSION": "21"})
                self.build(operation)
                environment = json.loads(self.env_log.read_text().splitlines()[-1])
                self.assertEqual(environment["IMAGE_REF"], "example/android:existing")
                self.assertTrue(all(command[:2] == ["docker", "compose"] for command in self.commands()))

    def test_multi_arch_without_publish_is_rejected_before_docker(self):
        result = self.build("-b", "-m", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.commands(), [])

    def test_desktop_dependency_treats_timezone_as_literal_data(self):
        marker = Path(self.temp.name) / "unexpected"
        self.build("-b", "--no-cn-mirror", "-z", f"UTC'; touch {marker}; #")
        self.assertFalse(marker.exists())

    def test_stop_uses_kvm_compose(self):
        self.build("-T", "--no-cn-mirror", "-z", "UTC")
        self.assertTrue(any("docker/compose/docker-compose.kvm.yml" in args and "down" in args for args in self.commands()))

    def test_removed_options_and_unsupported_desktops_fail(self):
        for args in (("--dev",), ("--system-image", "unused"), ("-b", "-s", "arch", "--no-cn-mirror"), ("-b", "-s", "ubuntu", "-v", "resolute", "--no-cn-mirror")):
            with self.subTest(args=args):
                result = self.build(*args, check=False)
                self.assertNotEqual(result.returncode, 0, result.stdout)


if __name__ == "__main__":
    unittest.main()
