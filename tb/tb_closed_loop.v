// Closed loop: the whole chip, and a simulated MOSFET that really heats up and cools down.
//
//      +---- drive_on ----> board (junction, 3 more layers, heatsink, sensor) ----+
//      |                                                                          |
//      +---- chip <---- serial messages <---- power and heatsink readings <-------+
//
// Once per time step the testbench measures for how many clocks drive_on was 1, heats the
// board with that, and sends the readings. Pass marks:
//   1. the TRUE junction temperature never reaches 175 C. (With +must_overheat it has to: that shows
//      that a story is dangerous enough to catch the settings from before the review.)
//   2. the MOSFET is never switched on again earlier than 16,384 steps after a shutdown,
//   3. every switch happens on the step that model/make_loop_vectors.py predicted,
//      and the hottest temperature agrees within 0.01 C.
// A step lasts 300 clocks here instead of 1,000, only to save simulation time.
`timescale 1ns/1ns
`default_nettype none

module tb_closed_loop;
    localparam integer WAIT_STEPS = 16384, HALF = 250;
`ifdef AS_BUILT
    localparam integer STEP_CLOCKS = 1000;
`else
    localparam integer STEP_CLOCKS = 300;
`endif

    reg clk = 0, rst_n = 0, cs_n = 1, sck = 0, mosi = 0;
    wire drive_on, too_hot, no_data, bad_frame, clipped;
`ifdef AS_BUILT                                      // exactly the chip that gets built: no parameter is overridden
    thermaguard dut (
`else
    thermaguard #(.STEP_CLOCKS(STEP_CLOCKS), .WAIT_STEPS(WAIT_STEPS)) dut (
`endif
        .clk(clk), .rst_n(rst_n), .cs_n(cs_n), .sck(sck), .mosi(mosi), .drive_on(drive_on),
        .too_hot(too_hot), .no_data(no_data), .bad_frame(bad_frame), .clipped(clipped));
    always #50 clk = ~clk;

    // ------------------------------------------------------------------ the board
    real A [0:35]; real B [0:11]; real x [0:5]; real y [0:5];
    real gain, offset, sensor_error, air, power, hottest, reading, want_hottest, at_on, trouble_at;

    task heat;                                       // one time step of 100 us
        integer r, c;
        begin
            for (r = 0; r < 6; r = r + 1) begin
                y[r] = B[2 * r] * power + B[2 * r + 1] * air;
                for (c = 0; c < 6; c = c + 1) y[r] = y[r] + A[6 * r + c] * x[c];
            end
            for (r = 0; r < 6; r = r + 1) x[r] = y[r];
        end
    endtask

    // ----------------------------------------------------------------- the sender
    reg [47:0] m; reg [7:0] crc; integer b, code_p, code_t, own, limit, restart, margin; event send;
    always @(send) begin
        reading = power * gain + offset; if (step == 0 || reading < 0) reading = 0;
        code_p = $floor(reading * 64 + 0.5); if (code_p > 65535) code_p = 65535;
        code_t = $floor((x[5] + sensor_error) * 16 + 0.5);
        m = {8'hCA, code_p[15:0], code_t[15:0], 8'h00};
        if (own != 0 && step == 2) m = {8'hF4, limit[15:0], margin[3:0], restart[11:0], 8'h00};   // settings instead of a reading
        crc = 8'hFF;
        for (b = 47; b >= 8; b = b - 1) crc = {crc[6:0], 1'b0} ^ ((crc[7] ^ m[b]) ? 8'h07 : 8'h00);
        m[7:0] = crc;
        cs_n = 0;
        for (b = 47; b >= 0; b = b - 1) begin mosi = m[b]; #HALF sck = 1; #HALF sck = 0; end
        #HALF cs_n = 1;
    end

    // ------------------------------------------------------------------ the story
    reg [8*200-1:0] dir; reg [8*64-1:0] name; reg [8*280-1:0] path;
    integer f, got, i, k, step, steps, trouble, length, n_events, n_loads, on_clocks;
    integer ev_step [0:63]; integer ev_on [0:63]; integer load_steps [0:15]; real load_w [0:15];
    integer part, left, silent, seen, wrong, last_off; reg was, done, dead, must; real load;

    task problem(input [8*60-1:0] what);
        begin wrong = wrong + 1; if (wrong <= 3) $display("      WRONG: %0s, step %0d, junction %0.2f C", what, step, x[0]); end
    endtask

    initial begin
        if (!$value$plusargs("dir=%s", dir)) dir = "build/loop";
        if (!$value$plusargs("test=%s", name)) name = "22a_designed_board";
        wrong = 0;
        $sformat(path, "%0s/%0s/board.txt", dir, name); f = $fopen(path, "r");
        for (i = 0; i < 36; i = i + 1) got = $fscanf(f, "%f", A[i]);
        for (i = 0; i < 12; i = i + 1) got = $fscanf(f, "%f", B[i]);
        for (i = 0; i < 6; i = i + 1)  got = $fscanf(f, "%f", x[i]);
        got = $fscanf(f, "%f %f %f %f", gain, offset, sensor_error, air);
        if (got != 4) begin $display("FAIL  can't read %0s", path); $finish(0); end
        $fclose(f);
        $sformat(path, "%0s/%0s/story.txt", dir, name); f = $fopen(path, "r");
        got = $fscanf(f, "%d %d %f %d %d %f %d %d %d %d %d", steps, trouble, trouble_at, length, n_events, want_hottest, n_loads,
                      own, limit, restart, margin);
        must = $test$plusargs("must_overheat");
        for (i = 0; i < n_loads; i = i + 1) got = $fscanf(f, "%d %f", load_steps[i], load_w[i]);
        for (i = 0; i < n_events; i = i + 1) got = $fscanf(f, "%d %d", ev_step[i], ev_on[i]);
        if (got != 2) begin $display("FAIL  can't read %0s", path); $finish(0); end
        $fclose(f);

        $display("  %0s", name);
        power = 0; hottest = -999; done = (trouble == 0); silent = 0; seen = 0; was = 0; part = 0; left = load_steps[0];
        last_off = -1; at_on = 0;                    // it counts as switched off just before step 0
        #1005 rst_n = 1;
        repeat (STEP_CLOCKS + 42) @(negedge clk);    // 40 clocks after the first tick
        for (step = 0; step < steps; step = step + 1) begin
            dead = 0;
            if (step > 0) heat;
            if (x[0] > hottest) hottest = x[0];
            if (x[0] >= 175.0 && !must) problem("the junction reached 175 C");
            if (!done && x[0] >= trouble_at) begin
                done = 1;
                if (trouble == 1) begin
                    $display("      step %6d  RESET at a true junction of %0.1f C", step, x[0]);
                    dead = 1; rst_n = 0; #1;
                    if (drive_on !== 1'b0) problem("still on during a reset");
                end else begin $display("      step %6d  the sender goes silent at %0.1f C for %0d steps", step, x[0], length); silent = length; end
            end
            if (silent > 0) silent = silent - 1; else if (!dead) -> send;
            on_clocks = 0;
            for (k = 0; k < STEP_CLOCKS; k = k + 1) begin
                if (drive_on === 1'b1) on_clocks = on_clocks + 1; else if (drive_on !== 1'b0) problem("drive_on is unknown");
                if (dead && k == STEP_CLOCKS - 42) #10 rst_n = 1; // the chip's next tick then falls where it would have been
                @(negedge clk);
            end
            load = load_w[part]; left = left - 1;
            if (left == 0 && part < n_loads - 1) begin part = part + 1; left = load_steps[part]; end
            power = load * on_clocks / STEP_CLOCKS;
            if (drive_on !== was) begin
                $display("      step %6d  %0s  true junction %0.1f C, heatsink %0.1f C, load %0.0f W", step, drive_on ? "ON " : "OFF", x[0], x[4], load);
                if (seen >= n_events || ev_step[seen] != step || ev_on[seen] != drive_on) problem("not the step that Python predicted");
                if (drive_on && step - last_off < WAIT_STEPS) problem("on again too early");
                if (!drive_on) last_off = step;
                seen = seen + 1; was = drive_on;
            end
        end
        if (must && hottest < 175.0) problem("this story should have overheated");
        if (!done) problem("the reset or the silence never came");
        if (seen != n_events) problem("fewer switches than Python predicted");
        if (hottest - want_hottest > 0.01 || want_hottest - hottest > 0.01) problem("hottest temperature differs from Python");
        $display("%0s  %0s  %0d steps  hottest true junction %0.2f C (limit 175)  %0d switches as predicted  %0d wrong",
                 wrong == 0 ? "PASS" : "FAIL", name, steps, hottest, seen, wrong);
        $finish(0);
    end
endmodule
