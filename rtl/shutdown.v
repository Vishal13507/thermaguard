// ThermaGuard shutdown logic (SPEC_CHIP.md, section 5)
//
// Decides whether the MOSFET may be on. One rule for off, one for on:
//
//   OFF  at once, when the estimate reaches the limit, or can't be trusted,
//        or when readings are missing.
//   ON   when nothing has been wrong for WAIT_STEPS estimates in a row,
//        and the estimate is below the restart temperature.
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
    input  wire signed [15:0] limit,         // off at or above this, 1/64 C
    input  wire signed [15:0] restart,       // on again only below this, 1/64 C
    output reg                drive_on,      // 1 = the MOSFET may be on
    output reg                too_hot        // the last shutdown was for temperature
);

    localparam [13:0] LAST = WAIT_STEPS - 1;

    reg [13:0] good_steps;                   // good estimates in a row while off

    wire hot = (t_junction >= limit) || clipped;

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            drive_on   <= 1'b0;
            too_hot    <= 1'b0;
            good_steps <= 14'd0;
        end else if (no_data) begin          // doesn't even wait for the filter
            drive_on   <= 1'b0;
            good_steps <= 14'd0;
        end else if (est_valid) begin
            if (hot) begin
                drive_on   <= 1'b0;
                too_hot    <= 1'b1;
                good_steps <= 14'd0;
            end else if (!drive_on) begin
                if (good_steps != LAST)
                    good_steps <= good_steps + 14'd1;
                else if (t_junction < restart) begin
                    drive_on <= 1'b1;
                    too_hot  <= 1'b0;
                end
            end
        end

endmodule

`default_nettype wire
