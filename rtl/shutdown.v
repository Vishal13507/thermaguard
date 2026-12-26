// ThermaGuard shutdown logic (SPEC_CHIP.md, section 5)
//
// Decides whether the MOSFET may be on. One rule for off, one for on:
//
//   OFF  at once, when the CAUTIOUS temperature reaches the limit, or the
//        estimate can't be trusted, or readings are missing.
//   ON   when nothing has been wrong for WAIT_STEPS estimates in a row,
//        and the cautious temperature is below the restart temperature.
//
// THE CAUTIOUS TEMPERATURE
//   rise     = estimate - heatsink reading
//   cautious = estimate + margin/8 * rise
//
//   The heatsink is measured. The rise above it is calculated from R and C
//   values that may be wrong for this board. So the safety margin belongs on
//   the rise. A cold start is all rise and gets a big margin, a warm board
//   gets a small one.
//
// A reset is OFF too, and works even when the clock has stopped.

`default_nettype none

module shutdown #(
    parameter integer WAIT_STEPS = 16384     // 1.6384 s in steps of 100 us. At most 16384
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               no_data,       // readings are missing
    input  wire               est_valid,     // high for one clock: there is a new estimate
    input  wire signed [15:0] t_junction,    // the estimate, 1/64 C
    input  wire               clipped,       // the estimate may be too low
    input  wire signed [12:0] sink,          // the newest heatsink reading, 1/16 C
    input  wire signed [15:0] limit,         // off at or above this, 1/64 C
    input  wire signed [11:0] restart,       // on again only below this, 1/4 C
    input  wire         [3:0] margin,        // eighths of the rise that are added on top
    output reg                drive_on,      // 1 = the MOSFET may be on
    output reg                too_hot        // the last shutdown was for temperature
);

    localparam [13:0] LAST = WAIT_STEPS - 1;

    reg [13:0] good_steps;                   // good estimates in a row while off

    // Everything below is in 1/512 C (8 times finer than the estimate), so that
    // the eighths of the margin need no rounding at all.
    wire signed [16:0] difference = t_junction - $signed({sink, 2'b00});
    wire        [15:0] rise       = difference[16] ? 16'd0 : difference[15:0];   // never below 0
    wire        [19:0] extra      = margin * rise;
    wire signed [21:0] cautious   = $signed({t_junction, 3'b000}) + $signed({2'b00, extra});

    wire hot  = (cautious >= $signed({limit, 3'b000})) || clipped;
    wire cool =  cautious <  $signed({restart, 7'b0000000});

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            drive_on   <= 1'b0;
            too_hot    <= 1'b0;
            good_steps <= 14'd0;
        end else if (no_data) begin          // doesn't even wait for the filter
            drive_on   <= 1'b0;
            good_steps <= 14'd0;             // too_hot stays: while the MOSFET is on it is always 0
        end else if (est_valid) begin
            if (hot) begin
                drive_on   <= 1'b0;
                if (drive_on) too_hot <= 1'b1;
                good_steps <= 14'd0;
            end else if (!drive_on) begin
                if (good_steps != LAST)
                    good_steps <= good_steps + 14'd1;
                else if (cool) begin
                    drive_on <= 1'b1;
                    too_hot  <= 1'b0;
                end
            end
        end

endmodule

`default_nettype wire
