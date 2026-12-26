// ThermaGuard, the whole chip (SPEC_CHIP.md)
//
//   cs_n, sck, mosi -> serial_in -> newest reading -> thermal_filter -> shutdown -> drive_on
//                          |                                               ^
//                          +------ limit, margin, restart temperature -----+
//
// The chip makes its own 100 us step. It never trusts the sender's timing,
// because the filter's constants are only right for steps of exactly 100 us.

`default_nettype none

module thermaguard #(
    parameter integer STEP_CLOCKS = 1000,    // 100 us at 10 MHz. At most 1024
    parameter integer WAIT_STEPS  = 16384    // 1.6384 s
) (
    input  wire clk,                         // 10 MHz
    input  wire rst_n,                       // reset, active low, may come at any moment
    input  wire cs_n,
    input  wire sck,
    input  wire mosi,
    output wire drive_on,                    // 1 = the MOSFET may be on
    output wire too_hot,                     // the last shutdown was for temperature
    output wire no_data,                     // readings are missing
    output wire bad_frame,                   // the last message was refused
    output wire clipped                      // a reading or the estimate was at its top
);

    localparam signed [15:0] LIMIT_0   = 16'sd9056;   // 141.5 C x 64
    localparam signed [11:0] RESTART_0 = 12'sd360;    //  90 C x 4
    localparam         [3:0] MARGIN_0  = 4'd5;        // 5/8 of the rise on top

    // -------------------------------------------------------------------- reset
    // Goes into effect at once, without needing the clock. Ends in step with the
    // clock, two edges later, so that every part wakes up at the same moment.
    reg [1:0] rst_s;

    always @(posedge clk or negedge rst_n)
        if (!rst_n) rst_s <= 2'b00;
        else        rst_s <= {rst_s[0], 1'b1};

    wire awake = rst_s[1];

    // ------------------------------------------------------------- serial input
    wire               got_reading, got_settings;
    wire        [15:0] a;
    wire signed [15:0] b;

    serial_in serial (
        .clk(clk), .rst_n(awake), .cs_n(cs_n), .sck(sck), .mosi(mosi),
        .got_reading(got_reading), .got_settings(got_settings), .a(a), .b(b), .bad_frame(bad_frame));

    // ------------------------------------------------- the settings, always together
    reg signed [15:0] limit;
    reg signed [11:0] restart;
    reg         [3:0] margin;

    always @(posedge clk or negedge awake)
        if (!awake) begin
            limit   <= LIMIT_0;
            restart <= RESTART_0;
            margin  <= MARGIN_0;
        end else if (got_settings) begin
            limit   <= a;
            restart <= b[11:0];
            margin  <= b[15:12];
        end

    // ------------------------------------------------------------ our own 100 us
    reg [9:0] clocks;
    wire      tick = (clocks == STEP_CLOCKS - 1);

    always @(posedge clk or negedge awake)
        if (!awake) clocks <= 10'd0;
        else        clocks <= tick ? 10'd0 : clocks + 10'd1;

    // -------------------------------------------------------- the newest reading
    reg        [15:0] power;
    reg signed [12:0] sink;
    reg               any;                   // at least one good reading since the reset
    reg               fresh;                 // a good reading since the last tick
    reg         [1:0] missing;               // ticks in a row without one. Stops at 2

    // Two readings in one step: keep the higher power, so a short spike can't get lost.
    wire keep_power = fresh && !tick && (power > a);

    always @(posedge clk or negedge awake)
        if (!awake) begin
            power   <= 16'd0;
            sink    <= 13'sd0;
            any     <= 1'b0;
            fresh   <= 1'b0;
            missing <= 2'd2;                 // no readings yet is the same as readings missing
        end else begin
            if (tick) begin
                fresh <= 1'b0;
                if (fresh)                missing <= 2'd0;
                else if (missing != 2'd2) missing <= missing + 2'd1;
            end
            if (got_reading) begin           // on the same clock as a tick: it belongs to the next step
                if (!keep_power) power <= a;
                sink  <= b[12:0];            // fits, because serial_in checked the range
                any   <= 1'b1;
                fresh <= 1'b1;
            end
        end

    assign no_data = missing[1];

    // ------------------------------------------------------ filter and shutdown
    wire signed [15:0] t_junction;
    wire               est_valid, clipped_inside;

    thermal_filter filter (
        .clk(clk), .rst_n(awake), .sample_valid(tick && any), .power_w(power), .t_sink(sink),
        .t_junction(t_junction), .out_valid(est_valid), .clipped(clipped_inside));

    // The filter's own reset waits for the clock. This makes the pin drop at once, like all others.
    assign clipped = clipped_inside && awake;

    shutdown #(.WAIT_STEPS(WAIT_STEPS)) decide (
        .clk(clk), .rst_n(awake), .no_data(no_data), .est_valid(est_valid), .t_junction(t_junction),
        .clipped(clipped), .sink(sink), .limit(limit), .restart(restart), .margin(margin), .drive_on(drive_on), .too_hot(too_hot));

endmodule

`default_nettype wire
