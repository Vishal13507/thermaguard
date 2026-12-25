// Self-checking testbench for thermal_filter.
//
// Every test is a file made by model/make_vectors.py. Each line is one action:
//     action  arg  power  sink  output  clipped  inside  reference
//       0  normal sample
//       1  hold reset for <arg> clocks, then a sample
//       2  start a sample, then reset <arg> clocks later: no result may come out
//       3  normal sample, but push in a second, wrong sample <arg> clocks later
//       4  wait <arg> clocks first (outputs must hold), then a sample
// Expected outputs come from the whole-number Python filter and must match
// bit for bit. "inside" is the exact sum of the 4 sections: it is compared too,
// because a wrong number could hide while the output sits at its top.
// "reference" is the exact answer in millionths of a degree.
//
// Inputs change on the falling clock edge and outputs are read there too, so
// nothing changes at the moment the filter looks at it.
`timescale 1ns/1ns
`default_nettype none

module tb_thermal_filter;
    localparam integer DELAY = 13;               // clocks from sample to result (SPEC.md 5)
    localparam integer NO_REF = -2147483647;     // the exact answer is outside the output range
    localparam integer LIMIT = 500000;           // 0.5 C in millionths

    reg clk = 0, rst_n = 0, sample_valid = 0;
    reg [15:0] power_w = 0;
    reg signed [12:0] t_sink = 0;
    wire signed [15:0] t_junction;
    wire out_valid, clipped;

    thermal_filter dut (.clk(clk), .rst_n(rst_n), .sample_valid(sample_valid), .power_w(power_w),
                        .t_sink(t_sink), .t_junction(t_junction), .out_valid(out_valid), .clipped(clipped));

    always #50 clk = ~clk;                       // 10 MHz

    integer file, got, i, k, seed;
    integer action, arg, p, t, want, want_clip, ref_u, promised, err;
    integer compared, wrong, worst, n_clip, silent, in_ref;                  // this test
    integer total = 0, total_wrong = 0, total_worst = 0, bad_tests = 0, tests = 0;
    reg signed [33:0] want_inside;
    reg signed [15:0] last_out; reg last_clip;
    reg [8*64-1:0] name; reg [8*200-1:0] dir; reg [8*260-1:0] path;

    task problem(input [8*40-1:0] what);
        begin
            wrong = wrong + 1;
            if (wrong <= 3)
                $display("      WRONG (%0s) sample %0d: power code %0d, sink code %0d, got %0d clip %b valid %b, expected %0d clip %0d",
                         what, compared, p, t, t_junction, clipped, out_valid, want, want_clip);
        end
    endtask

    task quiet(input integer clocks);            // outputs must hold and no result may appear
        begin
            for (k = 0; k < clocks; k = k + 1) begin
                @(negedge clk);
                silent = silent + 1;
                if (out_valid !== 1'b0) problem("result out of nowhere");
                if (t_junction !== last_out || clipped !== last_clip) problem("output did not hold");
            end
        end
    endtask

    task do_reset(input integer clocks);
        begin
            rst_n = 0; last_out = 0; last_clip = 0;
            quiet(clocks);                       // outputs must be 0 from the first clock on
            rst_n = 1;
        end
    endtask

    task start_sample;                           // readings are only there for one clock
        begin
            power_w = p; t_sink = t; sample_valid = 1;
        end
    endtask

    task after_start;                            // then rubbish on the pins: the filter must have kept its own copy
        begin
            sample_valid = 0; power_w = $random(seed); t_sink = $random(seed);
        end
    endtask

    task sample(input integer early);            // early > 0: a second sample that many clocks later
        begin
            start_sample;
            @(negedge clk); after_start;         // clock 0 took the sample
            if (out_valid !== 1'b0) problem("result too early");
            for (k = 1; k <= DELAY; k = k + 1) begin
                if (k == early) begin sample_valid = 1; power_w = ~p; t_sink = ~t; end
                @(negedge clk);
                if (k == early) after_start;
                if (k < DELAY && (out_valid !== 1'b0 || t_junction !== last_out)) problem("result too early");
            end
            compared = compared + 1;
            if (out_valid !== 1'b1) problem("no result in time");
            if (t_junction !== want || clipped !== want_clip[0]) problem("wrong value");
`ifndef OUTPUTS_ONLY
            if (dut.sum !== want_inside) problem("wrong sum inside");
`endif
            if (clipped === 1'b1) n_clip = n_clip + 1;
            if (ref_u != NO_REF) begin           // one output step is 1/64 C = 15625 millionths
                in_ref = in_ref + 1;
                err = t_junction * 15625 - ref_u;
                if (err < 0) err = -err;
                if (err > worst) worst = err;
            end
            last_out = t_junction; last_clip = clipped;
            quiet(1);                            // the flag lasts one clock, the value stays
        end
    endtask

    task run(input [8*64-1:0] file_name, input [8*64-1:0] title, input integer at_least);
        begin
            name = title; compared = 0; wrong = 0; worst = 0; n_clip = 0; silent = 0; in_ref = 0; promised = -1;
            $sformat(path, "%0s/%0s.txt", dir, file_name);
            file = $fopen(path, "r");
            if (file == 0) begin $display("      can't open %0s", path); wrong = 1; end
            else begin
                got = $fscanf(file, "%d", promised);
                do_reset(3);
                while ($fscanf(file, "%d %d %d %d %d %d %d %d", action, arg, p, t, want, want_clip, want_inside, ref_u) == 8) begin
                    case (action)
                        0: sample(0);
                        1: begin do_reset(arg); sample(0); end
                        2: begin
                               start_sample;
                               for (i = 0; i < arg; i = i + 1) begin
                                   @(negedge clk); after_start; silent = silent + 1;
                                   if (out_valid !== 1'b0) problem("result too early");
                               end
                               do_reset(1); after_start;
                               quiet(DELAY + 5);
                           end
                        3: begin sample(arg); quiet(DELAY + 5); end
                        4: begin quiet(arg); sample(0); end
                        default: problem("unknown action");
                    endcase
                end
                $fclose(file);
            end
            if (compared != promised || compared < at_least) begin
                $display("      WRONG: compared %0d samples, the file promised %0d, the spec asks for %0d", compared, promised, at_least);
                wrong = wrong + 1;
            end
            if (worst > LIMIT) begin $display("      WRONG: error above 0.5 C"); wrong = wrong + 1; end
            $display("%0s  %-44s %7d compared  %0d wrong  largest error %0d.%06d C (over %0d)  %0d clipped",
                     wrong == 0 ? "PASS" : "FAIL", name, compared, wrong, worst / 1000000, worst % 1000000, in_ref, n_clip);
            tests = tests + 1; total = total + compared; total_wrong = total_wrong + wrong;
            if (wrong != 0) bad_tests = bad_tests + 1;
            if (worst > total_worst) total_worst = worst;
            if (wrong != 0 && $test$plusargs("stop")) begin   // used by break_it.py to save time
                $display("RESULT: STOPPED AT THE FIRST FAILED TEST"); $finish(0);
            end
        end
    endtask

    initial begin
        seed = 20261225;
        if (!$value$plusargs("vectors=%s", dir)) dir = "build/vectors";
        run("01_zero",       "1  zero power, heatsink at 0 C",            1000);
        run("02_steps",      "2  steps in power and heatsink",           20000);
        run("03_bursts",     "3  single and repeated bursts",            50000);
        run("04_maximum",    "4  highest codes, then back to normal",    10000);
        run("05_cold",       "5  lowest heatsink code and -40 C",        10000);
        run("06_overflow",   "6  overflow: jumps between the extremes",  20000);
        run("07_random",     "7  random codes, whole range",             20000);
        run("08_realistic",  "8  random but realistic",                  20000);
        run("09_tiny",       "9  tiny change, 10 to 10.2 W",             20000);
        run("10_slow_hot",   "10 slow fault, heatsink above 128 C",      10000);
        run("11_resets",     "11 resets at random moments",              10000);
        run("12_mid_reset",  "12 reset in every clock of a calculation",  1000);
        run("13_too_early",  "13 a second sample that comes too early",   1000);
        run("14_waiting",    "14 long waits and 1,000-clock spacing",      500);
        $display("");
        $display("TOTAL: %0d tests, %0d samples compared bit for bit, %0d wrong, largest error %0d.%06d C (limit 0.5 C)",
                 tests, total, total_wrong, total_worst / 1000000, total_worst % 1000000);
        if (bad_tests == 0 && tests == 14) $display("RESULT: ALL TESTS PASSED");
        else $display("RESULT: %0d TESTS FAILED", bad_tests);
        $finish(0);
    end
endmodule
