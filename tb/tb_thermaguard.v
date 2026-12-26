// Self-checking testbench for the whole chip, through its real pins.
//
// Every test is a folder made by model/make_chip_vectors.py:
//     frames.txt     messages: start in ns, half period, lead, number of bits, the bits
//     toggles.txt    ns and a wire to flip: 0 cs_n, 1 sck, 2 mosi (spikes), 3 rst_n
//     pins.txt       what the 5 output pins must be, and from which clock on
//     estimates.txt  the filter's estimate at every step, and on which clock
//     plan.txt       how many of everything there must be
// The expected values come from model/chip_model.py. All 5 pins are compared on EVERY clock.
`timescale 1ns/1ns
`default_nettype none

module tb_thermaguard;
    parameter integer STEP_CLOCKS = 600;
    parameter integer WAIT_STEPS  = 40;

    reg clk = 0;
    reg cs_base = 1, sck_base = 0, mosi_base = 0;     // what the sender does
    reg [3:0] flip = 4'b0000;                         // spikes on top of it. flip[3] is rst_n
    wire drive_on, too_hot, no_data, bad_frame, clipped;

`ifdef AS_BUILT                                       // exactly the chip that gets built: no parameter is overridden
    thermaguard dut (
`else
    thermaguard #(.STEP_CLOCKS(STEP_CLOCKS), .WAIT_STEPS(WAIT_STEPS)) dut (
`endif
        .clk(clk), .rst_n(flip[3]), .cs_n(cs_base ^ flip[0]), .sck(sck_base ^ flip[1]), .mosi(mosi_base ^ flip[2]),
        .drive_on(drive_on), .too_hot(too_hot), .no_data(no_data), .bad_frame(bad_frame), .clipped(clipped));

    always #50 clk = ~clk;                            // edge k is at 50 + 100 k ns

    reg [8*200-1:0] dir; reg [8*64-1:0] name; reg [8*280-1:0] path;
    integer f_plan, f_frames, f_flips, f_pins, f_est, got, i, w;
    integer checks, n_frames, n_flips, n_pins, n_est, n_off, n_on, n_refused;   // promised by the plan
    integer s_frames = 0, s_flips = 0, s_pins = 0, s_est = 0, s_off = 0, s_on = 0, s_refused = 0;   // seen
    integer min_off = 0, min_on = 0, min_est = 0;
    integer k = 0, wrong = 0, next_pins, next_est, want_est;
    reg [4:0] want, coming; reg was_on = 0, was_bad = 0, more_pins, more_est, no_judge = 0, go = 0;

    task open(output integer f, input [8*16-1:0] file);
        begin
            $sformat(path, "%0s/%0s/%0s.txt", dir, name, file);
            f = $fopen(path, "r");
            if (f == 0) begin $display("FAIL  can't open %0s", path); $finish(0); end
        end
    endtask

    task problem(input [8*40-1:0] what);
        begin
            wrong = wrong + 1;
            if (wrong <= 3)
                $display("      WRONG (%0s) clock %0d: pins on/hot/no data/bad/clipped %b%b%b%b%b, expected %b, estimate %0d, expected %0d",
                         what, k, drive_on, too_hot, no_data, bad_frame, clipped, want, dut.t_junction, want_est);
        end
    endtask

    // --------------------------------------------------------------- the sender
    reg [63:0] t0, t1; integer half, lead, bits; reg [127:0] value;
    initial begin
        wait (go);
        while ($fscanf(f_frames, "%d %d %d %d %h", t0, half, lead, bits, value) == 5) begin
            #(t0 - $time) cs_base = 0;
            for (i = bits - 1; i >= 0; i = i - 1) begin
                mosi_base = value[i];
                if (i == bits - 1) #(lead) sck_base = 1; else #(half) sck_base = 1;
                #(half) sck_base = 0;
            end
            #(lead) cs_base = 1;
            s_frames = s_frames + 1;
        end
    end

    // ---------------------------------------------------------- spikes and resets
    initial begin
        wait (go);
        while ($fscanf(f_flips, "%d %d", t1, w) == 2) begin
            #(t1 - $time) flip[w] = ~flip[w];
            s_flips = s_flips + 1;
        end
    end

    // --------------------------------------------------------------- the checker
    initial begin
        if (!$value$plusargs("dir=%s", dir)) dir = "build/chip";
        if (!$value$plusargs("test=%s", name)) name = "02_safe_bursts";
        got = $value$plusargs("min_off=%d", min_off); got = $value$plusargs("min_on=%d", min_on);
        got = $value$plusargs("min_steps=%d", min_est);
        open(f_plan, "plan"); open(f_frames, "frames"); open(f_flips, "toggles"); open(f_pins, "pins"); open(f_est, "estimates");
        got = $fscanf(f_plan, "%d %d %d %d %d %d %d %d", checks, n_frames, n_flips, n_pins, n_est, n_off, n_on, n_refused);
        more_pins = $fscanf(f_pins, "%d %b", next_pins, coming) == 2;
        more_est  = $fscanf(f_est, "%d %d", next_est, want_est) == 2;
        want = 5'b00100;
        go = 1;
        for (k = 0; k <= checks; k = k + 1) begin
            @(negedge clk);
            // One look per clock at everything. The work below is only needed when something should or does happen.
            if (k == next_pins || {drive_on, too_hot, no_data, bad_frame, clipped} !== want || dut.est_valid !== 1'b0) begin
                if (more_pins && k == next_pins) begin
                    want = coming; s_pins = s_pins + 1;
                    more_pins = $fscanf(f_pins, "%d %b", next_pins, coming) == 2;
                end
                if ({drive_on, too_hot, no_data, bad_frame, clipped} !== want) problem("wrong pins");
                if (dut.est_valid === 1'b1) begin
                    s_est = s_est + 1;
`ifndef PINS_ONLY
                    if (!more_est || k != next_est || dut.t_junction !== want_est) problem("wrong estimate");
`endif
                    more_est = $fscanf(f_est, "%d %d", next_est, want_est) == 2;
                end
                if (was_on && !drive_on) s_off = s_off + 1;
                if (!was_on && drive_on) s_on = s_on + 1;
                if (!was_bad && bad_frame) s_refused = s_refused + 1;
                was_on = drive_on; was_bad = bad_frame;
            end
            if (wrong != 0 && $test$plusargs("stop")) k = checks;      // used by break_chip.py to save time
        end
        if (s_frames != n_frames || s_flips != n_flips || s_pins != n_pins || s_est != n_est || s_off != n_off
            || s_on != n_on || s_refused != n_refused) begin
            wrong = wrong + 1;
            $display("      WRONG: seen %0d messages %0d flips %0d pin changes %0d steps %0d off %0d on %0d refused, the plan says %0d %0d %0d %0d %0d %0d %0d",
                     s_frames, s_flips, s_pins, s_est, s_off, s_on, s_refused, n_frames, n_flips, n_pins, n_est, n_off, n_on, n_refused);
        end
        if (s_off < min_off || s_on < min_on || s_est < min_est || min_est == 0) begin
            wrong = wrong + 1; $display("      WRONG: the test did too little (wanted %0d off, %0d on, %0d steps)", min_off, min_on, min_est);
        end
        $display("%0s  %-20s %9d clocks compared %6d steps %4d shutdowns %4d switch-ons %4d refused  %0d wrong",
                 wrong == 0 ? "PASS" : "FAIL", name, checks + 1, s_est, s_off, s_on, s_refused, wrong);
        $finish(0);
    end
endmodule
