// Test 21 of SPEC_CHIP.md: a reset must switch the MOSFET off even if the clock has stopped.
// Everything here is checked while the clock stands still.
`timescale 1ns/1ns
`default_nettype none

module tb_reset_no_clock;
    localparam integer STEP_CLOCKS = 300, WAIT_STEPS = 20;
    reg clk = 0, run = 0, rst_n = 0, cs_n = 1, sck = 0, mosi = 0;
    wire drive_on, too_hot, no_data, bad_frame, clipped;
    thermaguard #(.STEP_CLOCKS(STEP_CLOCKS), .WAIT_STEPS(WAIT_STEPS)) dut (
        .clk(clk), .rst_n(rst_n), .cs_n(cs_n), .sck(sck), .mosi(mosi), .drive_on(drive_on),
        .too_hot(too_hot), .no_data(no_data), .bad_frame(bad_frame), .clipped(clipped));
    always #50 if (run) clk = ~clk;

    integer checks = 0, wrong = 0, i, b, round, width;
    reg [47:0] m = 48'hCA_0000_0500_00; reg [7:0] crc = 8'hFF;      // 0 W, 80 C. The check byte is worked out below

    task check(input ok, input [8*70-1:0] what);
        begin checks = checks + 1; if (ok !== 1'b1) begin wrong = wrong + 1; $display("      WRONG: %0s (round %0d)", what, round); end end
    endtask

    task readings(input integer n);                             // one per step
        for (i = 0; i < n; i = i + 1) begin
            cs_n = 0;
            for (b = 47; b >= 0; b = b - 1) begin mosi = m[b]; #250 sck = 1; #250 sck = 0; end
            #250 cs_n = 1; #(STEP_CLOCKS * 100 - 24250);
        end
    endtask

    task pins_in_reset;                                         // SPEC_CHIP.md section 7, all at once and without a clock
        begin
            check(drive_on === 1'b0, "reset without a clock: drive_on must drop at once");
            check(no_data === 1'b1, "reset without a clock: no_data must be 1 at once");
            check({too_hot, bad_frame, clipped} === 3'b000, "reset without a clock: the other pins must be 0 at once");
        end
    endtask

    initial begin
        for (b = 47; b >= 8; b = b - 1) crc = {crc[6:0], 1'b0} ^ ((crc[7] ^ m[b]) ? 8'h07 : 8'h00);
        m[7:0] = crc; round = 0;
        // power-up: the clock hasn't started yet
        #7 pins_in_reset;
        for (round = 1; round <= 40; round = round + 1) begin
            run = 1; #300 rst_n = 1; #713;
            readings(WAIT_STEPS - 1); check(drive_on === 1'b0, "on too early after a reset");
            readings(4);              check(drive_on === 1'b1, "didn't switch on");
            // the clock stops, at another moment in every round
            #(round * 737) run = 0; #1000;
            check(drive_on === 1'b1, "SPEC_CHIP.md section 8: a stopped clock alone isn't noticed");
            width = 1 + (round % 8) * 13;                       // 1 to 92 ns, less than one clock
            rst_n = 0; #1 pins_in_reset;
            if (width > 1) #(width - 1); if (round % 2) rst_n = 1;
            #2000 check(drive_on === 1'b0, "drive_on must stay 0 after the reset, still without a clock");
            if (round % 2) begin                                // the reset is over before the clock comes back
                run = 1; #1013 readings(WAIT_STEPS - 1);
                check(drive_on === 1'b0, "a short reset without a clock must still cost the full wait");
                rst_n = 0; #1 check(drive_on === 1'b0, "off");
            end
        end
        // a reading at the top of its range: clipped and too_hot are 1 when the clock stops (review, problem 5)
        run = 1; #300 rst_n = 1; #713;
        readings(WAIT_STEPS + 3); check(drive_on === 1'b1, "didn't switch on");
        m = 48'hCA_FFFF_0500_00; crc = 8'hFF;
        for (b = 47; b >= 8; b = b - 1) crc = {crc[6:0], 1'b0} ^ ((crc[7] ^ m[b]) ? 8'h07 : 8'h00);
        m[7:0] = crc; readings(2);
        run = 0; #1000 check({drive_on, too_hot, clipped} === 3'b011, "a reading at its top must switch off, with too_hot and clipped");
        rst_n = 0; #1 pins_in_reset;
        $display("%0s  21_reset_without_clock  %0d checks  %0d wrong", wrong == 0 && checks == 328 ? "PASS" : "FAIL", checks, wrong);
        $finish(0);
    end
endmodule
