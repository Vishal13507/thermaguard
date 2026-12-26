// ThermaGuard serial input (SPEC_CHIP.md, section 3)
//
// Collects one message of 48 bits over three wires (SPI, mode 0, receive only):
//
//     8 bits what it is | 16 bits value A | 16 bits value B | 8 bits check byte
//
//     what it is    A                 B
//     0xCA reading  power             heatsink temperature
//     0xF4 settings shutdown limit    4 bits margin, 12 bits restart temperature
//
// Why 0xCA and 0xF4? If the chip misses clock pulses, or sees extra ones, every
// bit lands in the wrong place. These two bytes are chosen so that neither can
// turn into the other, or into itself, when a message slips by 1 to 7 bits.
//
// A message is checked when cs_n goes high again. Only if everything is right
// does got_reading or got_settings go high, for one clock. Otherwise nothing
// changes except bad_frame.

`default_nettype none

module serial_in (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               cs_n,          // low while a message is being sent
    input  wire               sck,           // serial clock: a bit is read when it rises
    input  wire               mosi,          // serial data
    output wire               got_reading,   // high for one clock: a and b hold a good reading
    output wire               got_settings,  // high for one clock: a and b hold good settings
    output wire        [15:0] a,
    output wire signed [15:0] b,
    output reg                bad_frame      // the last message was refused
);

    localparam [7:0] READING = 8'hCA, SETTINGS = 8'hF4;

    localparam signed [15:0] COLDEST = -16'sd880,    // -55 C x 16: the sensor's rated range
                             HOTTEST =  16'sd2400,   // 150 C x 16
                             T_MAX   =  16'sd11200;  // 175 C x 64: the MOSFET's absolute maximum

    // ------------------------------------------- bring the wires into our clock
    // The wires can change at any moment, even exactly on our clock edge. Then a
    // flip-flop may hesitate. The second flip-flop gives it a full clock to settle.
    // The third one remembers the value before, so we can see a wire go up.
    reg [2:0] cs_s, sck_s;
    reg [1:0] mosi_s;

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            cs_s   <= 3'b111;                // as if no message is being sent
            sck_s  <= 3'b000;
            mosi_s <= 2'b00;
        end else begin
            cs_s   <= {cs_s[1:0], cs_n};
            sck_s  <= {sck_s[1:0], sck};
            mosi_s <= {mosi_s[0], mosi};
        end

    wire idle    = cs_s[1];
    wire ended   = cs_s[1] && !cs_s[2];      // cs_n just went high: the message is over
    wire new_bit = sck_s[1] && !sck_s[2] && !idle;

    // ----------------------------------------------------------- collect the bits
    reg [39:0] data;                         // the first 40 bits. The check byte isn't stored
    reg  [5:0] count;                        // bits so far. Stops at 49, which means "too many"
    reg  [7:0] crc;                          // the check: starts at 0xFF, 0 at the end if every bit is right

    wire       flip = crc[7] ^ mosi_s[1];    // one step of the division by the polynomial 0x07

    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin
            data  <= 40'd0;
            count <= 6'd0;
            crc   <= 8'hFF;
        end else if (idle) begin             // between messages: start clean
            count <= 6'd0;
            crc   <= 8'hFF;
        end else if (new_bit) begin
            if (count < 6'd40) data  <= {data[38:0], mosi_s[1]};
            if (count < 6'd49) count <= count + 6'd1;
            crc <= {crc[6:0], 1'b0} ^ (flip ? 8'h07 : 8'h00);
        end

    // ---------------------------------------------------------- is it a good one?
    assign a = data[31:16];
    assign b = data[15:0];
    wire signed [15:0] limit   = data[31:16];            // the same bits as a, but with a sign
    wire signed [15:0] restart = {data[11:0], 4'b0000};  // from 1/4 C to 1/64 C, like the limit

    wire whole       = (count == 6'd48) && (crc == 8'd0);
    wire reading_ok  = whole && (data[39:32] == READING)  && (b >= COLDEST) && (b <= HOTTEST);
    wire settings_ok = whole && (data[39:32] == SETTINGS) && (limit <= T_MAX) && (restart < limit);

    assign got_reading  = ended && reading_ok;
    assign got_settings = ended && settings_ok;

    always @(posedge clk or negedge rst_n)
        if (!rst_n)     bad_frame <= 1'b0;
        else if (ended) bad_frame <= !(reading_ok || settings_ok);

endmodule

`default_nettype wire
