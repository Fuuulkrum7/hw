#!/usr/bin/env python3
"""Optional RTL checks: python3 tools/tests/test_nv_dw_lsd.py.

Simulation uses Icarus; synthesis uses Yosys with the slang plugin.
Neither tool is required for RTL generation.
"""

from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "vmod/vlibs/NV_DW_lsd.v"
WIDTHS = (1, 2, 3, 4, 8, 16, 17, 32, 64, 129, 256)
TESTBENCH = """
module lsd_tb;
  parameter W = 8;
  parameter B = W-1;
  localparam EW = W > 1 ? $clog2(W) : 1;
  reg [W-1:0] a, expected_dec;
  reg [EW-1:0] expected_enc;
  wire [W-1:0] dec;
  wire [EW-1:0] enc;
  reg [4095:0] vectors;
  integer fd, status, count;
  NV_DW_lsd #(.a_width(W), .b_width(B)) dut(a, dec, enc);
  initial begin
    if (!$value$plusargs("vectors=%s", vectors)) $fatal(1, "missing vectors");
    fd = $fopen(vectors, "r");
    if (!fd) $fatal(1, "cannot open vectors");
    count = 0;
    while (!$feof(fd)) begin
      status = $fscanf(fd, "%h %h %h", a, expected_enc, expected_dec);
      if (status == 3) begin
        #1;
        if (enc !== expected_enc || dec !== expected_dec)
          $fatal(1, "W=%0d B=%0d a=%h enc=%h expected=%h dec=%h expected=%h",
                 W, B, a, enc, expected_enc, dec, expected_dec);
        count = count + 1;
      end else if (!$feof(fd)) $fatal(1, "invalid vector");
    end
    $fclose(fd);
    if (!count) $fatal(1, "no vectors checked");
    $display("checked %0d vectors, W=%0d B=%0d", count, W, B);
    $finish;
  end
endmodule
"""


class LeadingSignTests(unittest.TestCase):
    def run_tool(self, arguments, **kwargs):
        result = subprocess.run(arguments, capture_output=True, text=True, timeout=60,
                                **kwargs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    @unittest.skipUnless(shutil.which("iverilog") and shutil.which("vvp"),
                         "Icarus is not installed")
    def test_encoded_count_and_one_hot_position(self):
        with tempfile.TemporaryDirectory(prefix="nvdla-lsd-") as temporary:
            directory = Path(temporary)
            bench = directory / "lsd_tb.v"
            bench.write_text(TESTBENCH)
            rng = random.Random(0)
            # Exhaust all inputs through width 16; cover every leading-sign
            # count and random inputs at larger widths, including 32-bit SDP.
            for width, base in [(w, w - 1) for w in WIDTHS] + [(8, 0), (8, 3)]:
                with self.subTest(width=width, base=base):
                    mask = (1 << width) - 1
                    if width <= 16:
                        values = range(1 << width)
                    else:
                        values = {0, mask}
                        for bit in range(width):
                            values.update((1 << bit, mask ^ (1 << bit),
                                           (1 << bit) - 1, mask ^ ((1 << bit) - 1)))
                        values.update(rng.getrandbits(width) for _ in range(1000))
                        values = sorted(values)
                    vectors = directory / "vectors.txt"
                    enc_width = max(1, (width - 1).bit_length())
                    with vectors.open("w") as output:
                        for value in values:
                            magnitude = value ^ mask if value >> (width - 1) else value
                            encoded = min(width - 1, width - magnitude.bit_length() - 1)
                            position = (base - encoded) & ((1 << enc_width) - 1)
                            decoded = (1 << position) & mask
                            output.write(f"{value:x} {encoded:x} {decoded:x}\n")
                    executable = directory / "lsd.vvp"
                    self.run_tool(["iverilog", "-g2012", "-s", "lsd_tb",
                                   f"-Plsd_tb.W={width}", f"-Plsd_tb.B={base}",
                                   "-o", str(executable), str(bench), str(SOURCE)])
                    self.run_tool(["vvp", str(executable), "+vectors=" + str(vectors)])

    @unittest.skipUnless(shutil.which("yosys"), "Yosys is not installed")
    def test_read_slang_with_bounded_unrolling(self):
        plugin = subprocess.run(["yosys", "-Q", "-T", "-m", "slang", "-p",
                                 "help read_slang"], capture_output=True, text=True)
        if plugin.returncode:
            self.skipTest("Yosys slang plugin is not available")
        with tempfile.TemporaryDirectory(prefix="nvdla-lsd-") as temporary:
            wrapper = Path(temporary) / "lsd_synth_tb.v"
            shutil.copyfile(SOURCE, Path(temporary) / "NV_DW_lsd.v")
            ports = ["input [255:0] a"]
            instances = []
            for width in WIDTHS:
                enc_width = max(1, (width - 1).bit_length())
                ports.extend((f"output [{width-1}:0] dec_{width}",
                              f"output [{enc_width-1}:0] enc_{width}"))
                instances.append(
                    f"NV_DW_lsd #(.a_width({width})) dut_{width}"
                    f"(.a(a[{width-1}:0]), .dec(dec_{width}), .enc(enc_{width}));"
                )
            wrapper.write_text("module lsd_synth_tb(" + ",\n".join(ports) + ");\n"
                               + "\n".join(instances) + "\nendmodule\n")
            self.run_tool([
                "yosys", "-Q", "-T", "-m", "slang", "-p",
                'read_slang --top lsd_synth_tb --unroll-limit=512 '
                '-Werror=range-oob NV_DW_lsd.v lsd_synth_tb.v; '
                "hierarchy -check -top lsd_synth_tb; check -assert",
            ], cwd=temporary)


if __name__ == "__main__":
    unittest.main()
