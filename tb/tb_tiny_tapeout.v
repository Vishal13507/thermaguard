// The Tiny Tapeout wrapper (or the finished gates, run_gates.sh) side by side with the chip alone, both as they get built.
//
// Both get the same wires, from the same folders as tb_thermaguard.v (made by model/make_chip_vectors.py).
// All 24 outputs are compared on EVERY clock: 5 with the chip alone, 19 must be 0.
// The pins that mean nothing (ena, uio_in, 5 of ui_in) change at random all the time.
// The folders' expected values only fit the chip's real time step in test 01. There they are checked as well.
`timescale 1ns/1ps
`default_nettype none

module tb_tiny_tapeout;
    reg clk = 0;
    reg [3:0] flip = 4'b0000;                         // spikes and resets on top of the messages. flip[3] is rst_n
    reg cs_base = 1, sck_base = 0, mosi_base = 0;
    wire rst_n = flip[3], cs_n = cs_base ^ flip[0], sck = sck_base ^ flip[1], mosi = mosi_base ^ flip[2];
    reg [31:0] noise = 32'h1234ABCD;
    wire [7:0] ui_in = {noise[3:0], sck, noise[4], mosi, cs_n};
    wire [7:0] uo_out, uio_out, uio_oe;
    wire drive_on, too_hot, no_data, bad_frame, clipped;

    tt_um_vishal13507_thermaguard wrapped (
        .ui_in(ui_in), .uo_out(uo_out), .uio_in(noise[12:5]), .uio_out(uio_out), .uio_oe(uio_oe), .ena(noise[13]), .clk(clk), .rst_n(rst_n));

    thermaguard alone (.clk(clk), .rst_n(rst_n), .cs_n(cs_n), .sck(sck), .mosi(mosi),
        .drive_on(drive_on), .too_hot(too_hot), .no_data(no_data), .bad_frame(bad_frame), .clipped(clipped));

`ifdef GATES
    // The pins show little of what goes on inside. So the chip's memory is compared too, while it is awake.
    `include "inside.vh"                              // written by model/look_inside.py
    wire same_inside = !alone.awake || in_gates === in_rtl;
`else
    wire same_inside = 1'b1;
`endif

    always #50 clk = ~clk;

    reg [8*200-1:0] dir; reg [8*64-1:0] name; reg [8*280-1:0] path;
    integer f_plan, f_frames, f_flips, f_pins, got, i, w, half, lead, bits, k, checks, next_pins, steps = 0;
    integer wrong = 0, sent = 0, promised, skip, offs = 0, ons = 0, refused = 0, resets = 0, judged = 0, most = 2147483647;
    reg [63:0] t0, t1; reg [127:0] value; reg [4:0] want, coming; reg judge, more, go = 0, was_on = 0, was_bad = 0;

    initial begin
        wait (go);
        while ($fscanf(f_frames, "%d %d %d %d %h", t0, half, lead, bits, value) == 5) begin
            #(t0 - $time) cs_base = 0;
            for (i = bits - 1; i >= 0; i = i - 1) begin
                mosi_base = value[i];
                if (i == bits - 1) #(lead) sck_base = 1; else #(half) sck_base = 1;
                #(half) sck_base = 0;
            end
            #(lead) cs_base = 1; sent = sent + 1;
        end
    end

    initial begin
        wait (go);
        while ($fscanf(f_flips, "%d %d", t1, w) == 2) begin
            #(t1 - $time) flip = flip ^ (4'b0001 << w);   // the simulator Verilator 5.020 loses flip[w] = ~flip[w]
            if (w == 3) resets = resets + 1;
        end
    end

    initial begin
        if (!$value$plusargs("dir=%s", dir)) dir = "build/chip";
        if (!$value$plusargs("test=%s", name)) name = "01_real_numbers";
        got = $value$plusargs("clocks=%d", most);
        judge = $test$plusargs("judge");
        $sformat(path, "%0s/%0s/plan.txt", dir, name);    f_plan   = $fopen(path, "r");
        $sformat(path, "%0s/%0s/frames.txt", dir, name);  f_frames = $fopen(path, "r");
        $sformat(path, "%0s/%0s/toggles.txt", dir, name); f_flips  = $fopen(path, "r");
        $sformat(path, "%0s/%0s/pins.txt", dir, name);    f_pins   = $fopen(path, "r");
        if (f_plan == 0 || f_frames == 0 || f_flips == 0 || f_pins == 0) begin $display("FAIL  %0s: files are missing", name); $finish(0); end
        got = $fscanf(f_plan, "%d %d %d %d %d %d %d %d", checks, skip, skip, skip, skip, skip, skip, promised);
        if (checks > most) checks = most;
        more = $fscanf(f_pins, "%d %b", next_pins, coming) == 2; want = 5'b00100; go = 1;
        for (k = 0; k <= checks; k = k + 1) begin
            @(negedge clk);
            if (judge && more && k == next_pins) begin
                want = coming; judged = judged + 1; more = $fscanf(f_pins, "%d %b", next_pins, coming) == 2;
            end
            if (uo_out !== {3'b000, clipped, bad_frame, no_data, too_hot, drive_on} || uio_out !== 8'h00 || uio_oe !== 8'h00 || !same_inside
                || (judge && {drive_on, too_hot, no_data, bad_frame, clipped} !== want)) begin
                wrong = wrong + 1;
                if (wrong <= 3) $display("      WRONG clock %0d: uo_out %b, chip alone (clipped to drive_on) %b%b%b%b%b, uio_out %b uio_oe %b, same inside %b",
                                         k, uo_out, clipped, bad_frame, no_data, too_hot, drive_on, uio_out, uio_oe, same_inside);
            end
            if (wrong != 0 && $test$plusargs("stop")) k = checks;     // used by break_wrapper.py to save time
            if (alone.est_valid) steps = steps + 1;
            if (was_on && !drive_on) offs = offs + 1;
            if (!was_on && drive_on) ons = ons + 1;
            if (!was_bad && bad_frame) refused = refused + 1;
            was_on = drive_on; was_bad = bad_frame;
            noise = {noise[30:0], noise[31] ^ noise[21] ^ noise[1] ^ noise[0]};
        end
        if (judge && (more || judged == 0 || ons == 0 || offs == 0)) begin wrong = wrong + 1; $display("      WRONG: not everything that was expected happened"); end
        // Two sleeping chips agree as well. So the chip alone must have worked through its steps and seen the bad messages.
        if (steps < checks / 1000 * 9 / 10 || (checks < most && refused != promised)) begin
            wrong = wrong + 1; $display("      WRONG: %0d steps and %0d refused messages, but %0d were promised", steps, refused, promised);
        end
        if (sent == 0) begin wrong = wrong + 1; $display("      WRONG: no message was sent"); end
        $display("%0s  %-20s %9d clocks %6d steps %5d messages %4d reset edges %3d on %3d off %4d refused  %0d wrong%0s",
                 wrong == 0 ? "PASS" : "FAIL", name, checks + 1, steps, sent, resets, ons, offs, refused, wrong, judge ? "  (also against Python)" : "");
        $finish(0);
    end
endmodule
