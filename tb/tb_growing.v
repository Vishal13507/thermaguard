// Test 31: a slow fault that suddenly grows, on the chip exactly as it gets built, at the worst moment.
//
// Closed loop as in tb_closed_loop.v, but made for the 0.3 ms after the jump:
//   - the simulated board moves in steps of 5 us, so the hottest moment can't hide between two readings
//   - every message is over just after the chip's step has begun, so it waits a whole step
//   - with "lost" = 1 the first message that would show the jump has a wrong bit
//   - most stories start 5 s before the interesting moment. The chip only switches on below its restart
//     temperature, so there it first gets a high one, and the real one before anything happens
//   - what the thermal model leaves out just after a jump (BUGS.md 6) is added to the junction
// Pass marks: the junction stays below 175 C (with +must_overheat it has to pass it), and every switch
// and the hottest temperature are as model/make_growing_vectors.py predicted.
`timescale 1ns/1ns
`default_nettype none

module tb_growing;
    localparam integer STEP = 1000, BLOCK = 50, SAMPLE = 750, SEND = 755, HALF = 250, SWITCH = 20000;   // clocks, except HALF (ns) and SWITCH (steps)

    reg clk = 0, rst_n = 0, cs_n = 1, sck = 0, mosi = 0;
    wire drive_on, too_hot, no_data, bad_frame, clipped;
    thermaguard dut (.clk(clk), .rst_n(rst_n), .cs_n(cs_n), .sck(sck), .mosi(mosi), .drive_on(drive_on),
        .too_hot(too_hot), .no_data(no_data), .bad_frame(bad_frame), .clipped(clipped));   // no parameter is overridden
    always #50 clk = ~clk;

    real A [0:35]; real B [0:11]; real x [0:5]; real y [0:5]; real missing [0:99];
    real gain, offset, sensor_error, r_jc, air, first, second, trigger, want_hottest, load, power, energy, shown, hottest, reading;
    integer lost, own, easy, limit, restart, margin, n_events, steps, f, got, i, r, c, k, step, on, code_p, code_t, b, seen, wrong, since, after_jump;
    integer ev_step [0:63]; integer ev_on [0:63]; reg jumped, was, must, spoil; reg [47:0] m; reg [7:0] crc; event send;
    reg [8*200-1:0] dir; reg [8*64-1:0] name; reg [8*280-1:0] path;

    task heat;                                       // one block of 5 us
        begin
            power = load * on / BLOCK;
            for (r = 0; r < 6; r = r + 1) begin
                y[r] = B[2 * r] * power + B[2 * r + 1] * air;
                for (c = 0; c < 6; c = c + 1) y[r] = y[r] + A[6 * r + c] * x[c];
            end
            for (r = 0; r < 6; r = r + 1) x[r] = y[r];
            energy = energy + power;
            shown = x[0];
            if (jumped) begin
                since = since + 1;
                if (on > 0 && since < 100) shown = shown + (second - first) * r_jc * missing[since];
            end
            if (shown > hottest) hottest = shown;
        end
    endtask

    always @(send) begin
        crc = 8'hFF;
        for (b = 47; b >= 8; b = b - 1) crc = {crc[6:0], 1'b0} ^ ((crc[7] ^ m[b]) ? 8'h07 : 8'h00);
        m[7:0] = crc; if (spoil) m[20] = ~m[20];
        cs_n = 0;
        for (b = 47; b >= 0; b = b - 1) begin mosi = m[b]; #HALF sck = 1; #HALF sck = 0; end
        #HALF cs_n = 1;
    end

    task problem(input [8*60-1:0] what);
        begin wrong = wrong + 1; if (wrong <= 3) $display("      WRONG: %0s, step %0d, junction %0.2f C", what, step, x[0]); end
    endtask

    initial begin
        if (!$value$plusargs("dir=%s", dir)) dir = "build/loop";
        if (!$value$plusargs("test=%s", name)) name = "31a_G1";
        must = $test$plusargs("must_overheat"); wrong = 0;
        $sformat(path, "%0s/%0s/story.txt", dir, name); f = $fopen(path, "r");
        if (f == 0) begin $display("FAIL  can't open %0s", path); $finish(0); end
        for (i = 0; i < 36; i = i + 1) got = $fscanf(f, "%f", A[i]);
        for (i = 0; i < 12; i = i + 1) got = $fscanf(f, "%f", B[i]);
        for (i = 0; i < 6; i = i + 1)  got = $fscanf(f, "%f", x[i]);
        for (i = 0; i < 100; i = i + 1) got = $fscanf(f, "%f", missing[i]);
        got = $fscanf(f, "%f %f %f %f %f %f %f %f", gain, offset, sensor_error, r_jc, air, first, second, trigger);
        got = $fscanf(f, "%d %d %d %d %d %d %d %d %f", lost, own, easy, limit, restart, margin, steps, n_events, want_hottest);
        for (i = 0; i < n_events; i = i + 1) got = $fscanf(f, "%d %d", ev_step[i], ev_on[i]);
        if (got != 2) begin $display("FAIL  can't read %0s", path); $finish(0); end
        $fclose(f);

        $display("  %0s", name);
        load = first; energy = 0; hottest = -999; jumped = 0; since = 0; after_jump = 0; was = 0; seen = 0; on = 0; spoil = 0;
        #1005 rst_n = 1;
        repeat (STEP + 2) @(negedge clk);            // the chip's first tick has just been
        repeat (SAMPLE) @(negedge clk);
        for (step = 0; step < steps; step = step + 1) begin      // each round starts at the end of a reading
            if (!jumped && drive_on && x[0] >= trigger) begin
                jumped = 1; load = second;
                $display("      step %6d  THE LOAD JUMPS from %0.1f to %0.0f W at a true junction of %0.1f C, chip still on%0s", step, first, second, x[0],
                         lost ? ", and the next message gets lost" : "");
            end
            if (jumped) after_jump = after_jump + 1;
            reading = energy * BLOCK / STEP * gain + offset; if (energy == 0 || reading < 0) reading = 0;
            energy = 0;
            code_p = $floor(reading * 64 + 0.5); if (code_p > 65535) code_p = 65535;
            code_t = $floor((x[5] + sensor_error) * 16 + 0.5);
            m = {8'hCA, code_p[15:0], code_t[15:0], 8'h00};
            if (own == 1 && step == 2 || own == 2 && step == SWITCH) m = {8'hF4, limit[15:0], margin[3:0], restart[11:0], 8'h00};
            if (own == 2 && step == 2) m = {8'hF4, limit[15:0], margin[3:0], easy[11:0], 8'h00};      // a hot board: let the chip switch on first
            spoil = lost != 0 && after_jump == 2;
            on = 0;
            for (k = 0; k < STEP; k = k + 1) begin
                if (k == SEND - SAMPLE) -> send;
                if (drive_on === 1'b1) on = on + 1; else if (drive_on !== 1'b0) problem("drive_on is unknown");
                @(negedge clk);
                if (k % BLOCK == BLOCK - 1) begin heat; on = 0; end
            end
            if (drive_on !== was) begin
                if (seen >= n_events || ev_step[seen] != step || ev_on[seen] != drive_on) problem("not the step that Python predicted");
                $display("      step %6d  %0s  hottest so far %0.1f C, heatsink %0.1f C, load %0.0f W", step, drive_on ? "ON " : "OFF", hottest, x[4], load);
                seen = seen + 1; was = drive_on;
            end
        end
        if (hottest >= 175.0 && !must) problem("the junction reached 175 C");
        if (must && hottest < 175.0) problem("this story should have overheated");
        if (!jumped) problem("the load never jumped");
        if (seen != n_events) problem("fewer switches than Python predicted");
        if (hottest - want_hottest > 0.01 || want_hottest - hottest > 0.01) problem("hottest temperature differs from Python");
        $display("%0s  %0s  %0d steps  hottest true junction %0.2f C (limit 175)  %0d switches as predicted  %0d wrong",
                 wrong == 0 ? "PASS" : "FAIL", name, steps, hottest, seen, wrong);
        $finish(0);
    end
endmodule
