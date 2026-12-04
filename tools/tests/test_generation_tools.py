#!/usr/bin/env python3
"""Regression checks for preprocessing and build failure propagation.

Run with: python3 tools/tests/test_generation_tools.py
The tmake checks need the same Perl dependencies as a normal RTL build.
"""

from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class PreprocessingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nvdla vcp ")
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.source = self.directory / "input design.v"
        self.output = self.directory / "output design.vcp"

    def run_vcp(self, *arguments):
        return subprocess.run(
            ["perl", str(ROOT / "tools/bin/vcp"), "-i", str(self.source),
             "-o", str(self.output), *arguments],
            capture_output=True, text=True, check=False,
        )

    def test_verilog_tokens_and_cpp_options(self):
        include = self.directory / "include files"
        include.mkdir()
        (include / "width.h").write_text("#define WIDTH 8\n")
        self.source.write_text(
            '#include "width.h"\n'
            "//: print qq(wire [WIDTH-1:0] generated;);\n"
            "module example #(parameter VALUE = OPTION) ();\n"
            "wire [WIDTH-1:0] data;\nassign data = 8'hff;\nendmodule\n"
        )
        result = self.run_vcp("-inc", str(include), "-cpp", "cpp -DOPTION=23")
        self.assertEqual(result.returncode, 0, result.stderr)
        generated = self.output.read_text()
        self.assertRegex(generated, r"wire \[8\s*-1:0\] data;")
        self.assertIn("8'hff", generated)
        self.assertIn("#(parameter VALUE = 23)", generated)
        self.assertRegex(generated, r"//: print qq\(wire \[8\s*-1:0\] generated;\);")
        self.assertEqual(self.output.stat().st_mode & 0o777,
                         self.source.stat().st_mode & 0o777)

    def test_quoted_include_in_current_directory(self):
        (self.directory / "local.h").write_text("#define LOCAL_VALUE 42\n")
        self.source.write_text('#include "local.h"\nwire [LOCAL_VALUE:0] data;\n')
        result = subprocess.run(
            ["perl", str(ROOT / "tools/bin/vcp"), "-i", self.source.name,
             "-o", self.output.name], cwd=self.directory,
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(self.output.read_text(), r"wire \[42\s*:0\] data;")

    def test_cpp_failure_does_not_publish_partial_output(self):
        for contents in ('module example;\n#include "missing.h"\n',
                         "module example;\n#if 1\nendmodule\n"):
            with self.subTest(contents=contents):
                self.source.write_text(contents)
                result = self.run_vcp()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("cpp failed", result.stderr)
                self.assertFalse(self.output.exists())

    def test_failure_preserves_previous_target(self):
        self.source.write_text('#include "missing.h"\n')
        self.output.write_text("previous complete output\n")
        result = self.run_vcp()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.output.read_text(), "previous complete output\n")

    def test_pre_vcp_failure_is_propagated(self):
        result = self.run_vcp()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pre_vcp failed", result.stderr)
        self.assertFalse(self.output.exists())


class CdpConfigurationTests(unittest.TestCase):
    def test_generated_buffer_matches_datapath_instance(self):
        # Exercise the real spec -> defgen -> vcp -> eperl path. A frontend
        # must be able to read both files without elaborating an invalid buffer.
        cdp = ROOT / "vmod/nvdla/cdp"
        for project, selected, excluded in (
            ("nv_small", "NV_NVDLA_CDP_DP_bufferin_tp1", "NV_NVDLA_CDP_DP_bufferin"),
            ("nv_large", "NV_NVDLA_CDP_DP_bufferin", "NV_NVDLA_CDP_DP_bufferin_tp1"),
        ):
            with self.subTest(project=project), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)

                def run(arguments, **kwargs):
                    result = subprocess.run(arguments, capture_output=True, text=True, **kwargs)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    return result.stdout

                definitions = run(
                    ["cpp", "-undef", "-nostdinc", "-P", "-C", project + ".spec"],
                    cwd=ROOT / "spec/defs",
                )
                (directory / "project.def").write_text(definitions)
                run(["python3", str(ROOT / "tools/bin/defgen"),
                     "-i", str(directory / "project.def"),
                     "-o", str(directory / "project.h"), "-b", "c"])

                generated = {}
                for module in (selected, excluded, "NV_NVDLA_CDP_dp"):
                    preprocessed = directory / (module + ".vcp")
                    output = directory / (module + ".v")
                    run(["perl", str(ROOT / "tools/bin/vcp"),
                         "-i", str(cdp / (module + ".v")), "-o", str(preprocessed),
                         "-imacros", str(directory / "project.h"),
                         "-inc", str(ROOT / "vmod/include")], cwd=cdp)
                    run(["perl", "-I", str(ROOT / "vmod/plugins"), "-Meperl",
                         str(ROOT / "tools/bin/eperl"), "-o", str(output), str(preprocessed)])
                    generated[module] = output.read_text()

                self.assertIn("module " + selected + " (", generated[selected])
                self.assertNotRegex(generated[excluded], r"\bmodule\s+")
                # eperl retains generator statements as comments in the RTL.
                datapath = "\n".join(line.split("//", 1)[0] for line in
                                     generated["NV_NVDLA_CDP_dp"].splitlines())
                self.assertIn(selected + " u_NV_NVDLA_CDP_DP_bufferin", datapath)
                self.assertNotIn(excluded + " u_NV_NVDLA_CDP_DP_bufferin", datapath)


class BuildStatusTests(unittest.TestCase):
    def test_outdir_controls_make_products_and_logs(self):
        with tempfile.TemporaryDirectory(prefix="nvdla-tmake-outdir-") as temporary:
            directory = Path(temporary)
            (directory / "tools/etc").mkdir(parents=True)
            (directory / "tree.make").write_text("PROJECTS := nv_small\n")
            (directory / ".cleanme").write_text("test build\n")
            (directory / ".cleaned").write_text("test build\n")
            (directory / "tools/etc/build.config").write_text(
                "check:\n  sandbox:\n    - .\n"
            )
            (directory / "Makefile").write_text(
                "OUTDIR ?= outdir\n"
                "all:\n\tmkdir -p $(OUTDIR)/$(PROJECT)\n"
                "\tprintf 'generated RTL\\n' > $(OUTDIR)/$(PROJECT)/design.v\n"
            )
            result = subprocess.run(
                ["perl", str(ROOT / "tools/bin/tmake"), "-build", "check",
                 "-outdir", "generated-rtl"], cwd=directory,
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                (directory / "generated-rtl/nv_small/design.v").read_text(),
                "generated RTL\n",
            )
            self.assertTrue((directory / "generated-rtl/nv_small.check.log").is_file())
            self.assertFalse((directory / "outdir").exists())

    def run_build(self, projects, command):
        with tempfile.TemporaryDirectory(prefix="nvdla-tmake-") as temporary:
            directory = Path(temporary)
            (directory / "tools/etc").mkdir(parents=True)
            (directory / "tree.make").write_text("PROJECTS := " + projects + "\n")
            (directory / ".cleanme").write_text("test build\n")
            (directory / ".cleaned").write_text("test build\n")
            (directory / "tools/etc/build.config").write_text(
                "check:\n  sandbox:\n    - .\n  command: " + command + "\n"
            )
            return subprocess.run(
                ["perl", str(ROOT / "tools/bin/tmake"), "-build", "check"],
                cwd=directory, capture_output=True, text=True, check=False,
            )

    def test_successful_parallel_build(self):
        result = self.run_build("first second", "true")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[TMAKE]: DONE", result.stdout)

    def test_failed_project_fails_parallel_build(self):
        result = self.run_build("bad good", "test <project> = good")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("build failed for bad", result.stderr)
        self.assertIn("[TMAKE]: FAILED", result.stdout)
        self.assertNotIn("[TMAKE]: DONE", result.stdout)


if __name__ == "__main__":
    unittest.main()
