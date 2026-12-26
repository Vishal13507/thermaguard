// ThermaGuard thermal filter (SPEC.md, version 2)
//
// Turns power and heatsink readings into an estimated junction temperature.
// It does NOT decide when to shut down. That is a later block.
//
// THE IDEA
//   The path from the junction to the heatsink is split into 4 sections.
//   Each section holds one number that slides toward a target, like a
//   capacitor charging:
//
//       target    = R * power + g * heatsink temperature
//       new value = old value + k * (target - old value)
//
//   The junction temperature is the sum of the 4 values.
//
// HOW IT RUNS
//   One multiplier is shared, because a multiplier is the biggest part.
//   Each section needs 3 multiplications, so 3 clocks. After 4 x 3 = 12
//   clocks, one more clock rounds the sum and puts it on the output.
//
// NUMBER FORMAT
//   Whole numbers with an agreed binary point. "22 fraction bits" means the
//   stored number is the real one times 2^22.

`default_nettype none

module thermal_filter (
    input  wire               clk,
    input  wire               rst_n,         // reset, active low, read on the clock edge
    input  wire               sample_valid,  // high for one clock: new readings are here
    input  wire        [15:0] power_w,       // watts, 6 fraction bits, never negative
    input  wire signed [12:0] t_sink,        // heatsink, degrees C, 4 fraction bits
    output reg  signed [15:0] t_junction,    // junction, degrees C, 6 fraction bits
    output reg                out_valid,     // high for one clock: t_junction is new
    output reg                clipped        // something was at its top: estimate may be too low
);

    // ------------------------------------------------------------ the steps
    localparam [2:0] IDLE   = 3'd0,          // wait for readings
                     POWER  = 3'd1,          // work out R * power
                     SINK   = 3'd2,          // work out g * heatsink temperature
                     SLIDE  = 3'd3,          // move this section toward its target
                     FINISH = 3'd4;          // round the sum and send it out

    reg [2:0] step;
    reg [1:0] n;                             // which section, 0 to 3
    reg       first;                         // 1 until the first result after a reset

    // ----------------------------------------------------------- the memory
    reg        [15:0] power_q;               // readings, kept while we calculate
    reg signed [12:0] sink_q;
    reg signed [33:0] state [0:3];           // the 4 sections: 1 sign, 11 whole, 22 fraction bits
    reg signed [33:0] sum;                   // adds up the 4 new values
    reg signed [33:0] from_power;            // R * power
    reg signed [33:0] from_sink;             // g * heatsink temperature

    // -------------------------------------------------- constants (SPEC.md 1)
    reg        [15:0] r_code;                // R, 16 fraction bits
    reg signed [15:0] g_code;                // g, 14 fraction bits. The four add up to 16384 = 1
    reg        [15:0] m_code;                // k = m_code / 2^(16 + extra shift)

    always @* begin
        case (n)
            2'd0:    begin r_code = 16'd4534;  g_code =  16'sd0;     m_code = 16'd44736; end
            2'd1:    begin r_code = 16'd8744;  g_code =  16'sd10;    m_code = 16'd55716; end
            2'd2:    begin r_code = 16'd29214; g_code = -16'sd1548;  m_code = 16'd64110; end
            default: begin r_code = 16'd55867; g_code =  16'sd17922; m_code = 16'd40703; end
        endcase
    end

    // ------------------------------------------------ where the section goes
    // Right after a reset there is no old value yet. Then the section starts
    // where it would sit with no power, so the junction starts as warm as
    // the heatsink.
    wire signed [33:0] old_value = first ? from_sink : state[n];
    wire signed [34:0] distance  = from_power + from_sink - old_value;

    // --------------------------------------------------- the one multiplier
    reg signed [34:0] mul_a;
    reg signed [16:0] mul_b;                 // one bit wider than the codes, so they stay positive

    always @* begin
        case (step)
            POWER:   begin mul_a = {19'b0, power_q};               mul_b = {1'b0, r_code};        end
            SINK:    begin mul_a = {{22{sink_q[12]}}, sink_q};     mul_b = {g_code[15], g_code};  end
            default: begin mul_a = distance;                       mul_b = {1'b0, m_code};        end
        endcase
    end

    wire signed [51:0] product = mul_a * mul_b;

    // ------------------------------------- divide by 2^(16 + shift), rounded
    // Add half of the last kept bit first, then shift right and keep the sign.
    reg signed [51:0] moved;

    always @* begin
        case (n)
            2'd0:    moved = (product + (52'sd1 <<< 17)) >>> 18;
            2'd1:    moved = (product + (52'sd1 <<< 19)) >>> 20;
            2'd2:    moved = (product + (52'sd1 <<< 23)) >>> 24;
            default: moved = (product + (52'sd1 <<< 26)) >>> 27;
        endcase
    end

    wire signed [33:0] new_value = old_value + moved[33:0];

    // ----------------------------------- round the sum from 22 to 6 fraction bits
    wire signed [33:0] rounded = (sum + (34'sd1 <<< 15)) >>> 16;
    wire               too_big = rounded > 34'sd32767;      // more than the output can hold

    // ------------------------------------------------------ one step per clock
    always @(posedge clk) begin
        if (!rst_n) begin
            step       <= IDLE;
            n          <= 2'd0;
            first      <= 1'b1;              // so the old state values are never used again
            t_junction <= 16'sd0;
            out_valid  <= 1'b0;
            clipped    <= 1'b0;
            // Nothing below is needed for a right answer: each of these is written before it is used.
            // But a real flip-flop wakes up as 0 or 1 at random, and a simulation of the finished gates
            // can't work with "unknown". So the reset makes everything known (BUGS.md, 34).
            power_q    <= 16'd0;
            sink_q     <= 13'sd0;
            sum        <= 34'sd0;
            from_power <= 34'sd0;
            from_sink  <= 34'sd0;
            state[0]   <= 34'sd0;
            state[1]   <= 34'sd0;
            state[2]   <= 34'sd0;
            state[3]   <= 34'sd0;
        end else begin
            out_valid <= 1'b0;               // high for one clock only
            case (step)
                IDLE:
                    if (sample_valid) begin  // a sample that comes at any other time is ignored
                        power_q <= power_w;
                        sink_q  <= t_sink;
                        sum     <= 34'sd0;
                        n       <= 2'd0;
                        step    <= POWER;
                    end

                POWER: begin
                    from_power <= product[33:0];             // 6 + 16 = 22 fraction bits, fits as it is
                    step       <= SINK;
                end

                SINK: begin
                    from_sink <= {product[29:0], 4'b0000};   // 4 + 14 = 18 fraction bits, so 4 zeros more
                    step      <= SLIDE;
                end

                SLIDE: begin
                    state[n] <= new_value;
                    sum      <= sum + new_value;
                    n        <= n + 2'd1;
                    step     <= (n == 2'd3) ? FINISH : POWER;
                end

                default: begin               // FINISH
                    t_junction <= too_big ? 16'sd32767 : rounded[15:0];
                    clipped    <= too_big || (power_q == 16'hFFFF) || (sink_q == 13'sh0FFF);
                    out_valid  <= 1'b1;
                    first      <= 1'b0;
                    step       <= IDLE;
                end
            endcase
        end
    end

endmodule

`default_nettype wire
