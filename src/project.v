/*
 * ThermaGuard for Tiny Tapeout: only wires. The chip itself is in ../rtl/.
 *
 * The serial input sits where Tiny Tapeout's pin advice puts SPI on a Pmod
 * (CS, MOSI, MISO, SCK), only on the input pins, because this chip never sends:
 * https://www.tinytapeout.com/specs/pinouts
 */

`default_nettype none

module tt_um_vishal13507_thermaguard (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so it is ignored
    input  wire       clk,      // clock, must be 10 MHz
    input  wire       rst_n     // reset_n - low to reset
);

    thermaguard chip (
        .clk(clk), .rst_n(rst_n),
        .cs_n(ui_in[0]), .mosi(ui_in[1]), .sck(ui_in[3]),
        .drive_on(uo_out[0]), .too_hot(uo_out[1]), .no_data(uo_out[2]), .bad_frame(uo_out[3]), .clipped(uo_out[4]));

    assign uo_out[7:5] = 3'b000;
    assign uio_out     = 8'h00;
    assign uio_oe      = 8'h00;  // the two-way pins all stay inputs

    // List all unused inputs to prevent warnings
    wire _unused = &{ena, ui_in[7:4], ui_in[2], uio_in, 1'b0};

endmodule

`default_nettype wire
