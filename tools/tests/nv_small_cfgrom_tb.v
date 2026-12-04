// Smoke check of architectural nv_small properties through the real CFGROM.
`timescale 1ns/1ps
module nv_small_cfgrom_tb;
    reg [11:0] offset;
    reg write_enable = 0;
    wire [31:0] data;

    NV_NVDLA_CFGROM_rom dut (
        .reg_offset(offset), .reg_wr_data(32'hffffffff),
        .reg_wr_en(write_enable), .reg_rd_data(data),
        .nvdla_core_clk(1'b0), .nvdla_core_rstn(1'b1)
    );

    task check_read;
        input [11:0] address;
        input [31:0] expected;
        begin
            offset = address;
            #1;
            if (data !== expected)
                $fatal(1, "CFGROM[%h]: expected %h, got %h", address, expected, data);
        end
    endtask

    initial begin
        check_read(12'h000, 32'h00010001); // hardware version
        check_read(12'h038, 32'd8);        // CDMA atomic C
        check_read(12'h03c, 32'd8);        // CDMA atomic K
        check_read(12'h140, 32'd1);        // SDP BS throughput
        check_read(12'h144, 32'd1);        // SDP BN throughput
        check_read(12'h148, 32'd0);        // SDP EW disabled
        write_enable = 1;
        check_read(12'h000, 32'h00010001); // writes do not change ROM
        check_read(12'hffc, 32'd0);        // unmapped address
        $display("nv_small CFGROM smoke check passed");
        $finish;
    end
endmodule
