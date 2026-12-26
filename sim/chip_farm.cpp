// Plays the runs of TEST_PLAN_FINAL.md on the real chip, through its pins.
//
//   simulated board --power and heatsink readings--> cs_n, sck, mosi --> chip --> drive_on
//
// The board plays its case as if nothing ever switched it off. This program notes at which 100 us step
// drive_on drops. The chips are 512 at a time from make_farm.py (chip.h), or with -DRTL the untouched
// Verilog in Verilator. Both get exactly the same bits on every clock.
//
//   chip_farm DIR OUT [threads]     reads DIR/boards.bin, profiles.txt, runs.bin; writes OUT
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include <thread>
#include <vector>
#include "chip.h"

#ifdef LATE_MESSAGE
enum { SEND_AT = STEP_CLOCKS - 248 };       // each message is over just after the chip's step has begun, so it waits a whole step: the worst moment
#else
enum { SEND_AT = 40 };
#endif
enum { LANES = 512, QUIET_FROM = 30, QUIET_TO = SEND_AT + 243, RESET_ENDS = STEP_CLOCKS - 1 };   // the chip's tick then falls on clock 0 of our step
enum { DRIVE_ON, TOO_HOT, NO_DATA, BAD_FRAME, CLIPPED };
static const double DT = 1e-4, T_LIMIT = 175.0, P0 = 10.0;
struct Mask { uint64_t w[8]; bool get(int i) const { return w[i >> 6] >> (i & 63) & 1; }
              void set(int i, bool v) { uint64_t b = 1ull << (i & 63); if (v) w[i >> 6] |= b; else w[i >> 6] &= ~b; } };

#ifdef RTL
#include "Vthermaguard.h"
struct Farm {
    int full_until = 0; std::vector<std::unique_ptr<VerilatedContext>> ctx; std::vector<std::unique_ptr<Vthermaguard>> dut; Mask used{};
    Farm() { for (int i = 0; i < LANES; i++) { ctx.emplace_back(new VerilatedContext); dut.emplace_back(new Vthermaguard(ctx[i].get())); } }
    void clock(int, const Mask& rst_n, bool cs_n, bool sck, const Mask& mosi) {
        for (int i = 0; i < LANES; i++) if (used.get(i)) {
            Vthermaguard& d = *dut[i]; d.rst_n = rst_n.get(i); d.cs_n = cs_n; d.sck = sck; d.mosi = mosi.get(i);
            d.clk = 1; d.eval(); d.clk = 0; d.eval(); }
    }
    void pins(Mask p[5]) { for (int i = 0; i < LANES; i++) if (used.get(i)) { Vthermaguard& d = *dut[i];
        p[0].set(i, d.drive_on); p[1].set(i, d.too_hot); p[2].set(i, d.no_data); p[3].set(i, d.bad_frame); p[4].set(i, d.clipped); } }
};
#else
struct Farm {
    __m512i *s, *copy; Mask used{}; unsigned quiet_clocks = 0; int full_until = 0;
    Farm() { copy = (__m512i*)aligned_alloc(64, 64 * FLIPFLOPS); s = (__m512i*)aligned_alloc(64, 64 * FLIPFLOPS); memset(s, 0, 64 * FLIPFLOPS); }
    static __m512i all(bool v) { return _mm512_set1_epi64(v ? -1 : 0); }
    void clock(int c, const Mask& rst_n, bool cs_n, bool sck, const Mask& mosi) {
        __m512i r = _mm512_loadu_si512(rst_n.w), m = _mm512_loadu_si512(mosi.w);
        if (c < QUIET_FROM || c > QUIET_TO || c < full_until) { chip_clock(s, r, all(cs_n), all(sck), m); return; }
        bool test = ++quiet_clocks % 61 == 0;                         // every 61st quiet clock: both ways must agree
        if (test) { memcpy(copy, s, 64 * FLIPFLOPS); chip_clock(copy, r, all(cs_n), all(sck), m); }
        chip_clock_quiet(s, r, all(cs_n), all(sck), m);
        if (test && memcmp(copy, s, 64 * FLIPFLOPS)) { fprintf(stderr, "the quick way differs from the full one at clock %d\n", c); exit(1); }
    }
    void pins(Mask p[5]) { __m512i q[5]; chip_pins(s, q); for (int k = 0; k < 5; k++) _mm512_storeu_si512(p[k].w, q[k]); }
};
#endif

struct Board { double lam[6], V[36], Vi[36], Zp[6], Za[6], gain, offset, error, r_jc; };
struct Run { int32_t board, start, air, profile, first, last, limit, margin, restart, jump, lost; float second; };   // times in 100 us steps
// At step "jump" the load jumps to "second" watts (never if negative). lost: the first reading that would show it has a wrong bit
struct Result { int32_t status, step; double junction, hottest; uint64_t pins; int64_t steps; };
// status: 0 stayed on, 1 off in time, 2 the junction got to 175 C first, 3 off before the case began, 4 never switched on, 5 refused a message
struct Segment { double watts; int64_t steps; };
static std::vector<Board> boards; static std::vector<Run> runs; static std::vector<Result> results; static std::vector<int> order;
// missing: Vishay's curve minus the model, for every 1 us after a jump
static std::vector<std::vector<Segment>> profiles; static std::vector<double> missing; static std::atomic<size_t> next_run{0}; static std::atomic<long long> total{0};

struct Lane {
    int run = -1, age = 0, lead = 0; int64_t i = 0, left = 0; size_t part = 0; bool was_on = false;
    double x[6], old[6], A[36], Bp[6], Ba[6], power = 0, before = 0; Result r;

    void begin(int n) {
        run = n; age = 0; was_on = false; r = Result{0, 0, 0, -1e9, 1469598103934665603ull, 0};
        const Run& q = runs[n]; const Board& b = boards[q.board]; const auto& p = profiles[q.profile];
        double z[6], zs[6];
        for (int k = 0; k < 6; k++) {
            if (q.start == 0) z[k] = b.Zp[k] * P0 + b.Za[k] * q.air;                                  // warm: steady at 10 W
            else { z[k] = 0; for (int j = 0; j < 6; j++) z[k] += b.Vi[6 * k + j] * (q.start == 1 ? q.air : 90.0 - b.error); }
        }
        power = q.start == 0 ? P0 : 0;
        i = 0; part = 0; left = p[0].steps;
        while (i < q.first) {                                                                          // go straight to the first step that is played
            int64_t go = std::min<int64_t>(left, q.first - i); double w = p[part].watts;
            for (int k = 0; k < 6; k++) { zs[k] = b.Zp[k] * w + b.Za[k] * q.air; z[k] = zs[k] + (z[k] - zs[k]) * exp(b.lam[k] * DT * go); }
            i += go; left -= go; power = w;
            if (!left && part + 1 < p.size()) left = p[++part].steps;
        }
        for (int j = 0; j < 6; j++) { x[j] = 0; for (int k = 0; k < 6; k++) x[j] += b.V[6 * j + k] * z[k]; }
        for (int a = 0; a < 6; a++) {                                                                  // one step of 100 us
            Bp[a] = Ba[a] = 0;
            for (int c = 0; c < 6; c++) { A[6 * a + c] = 0; for (int k = 0; k < 6; k++) A[6 * a + c] += b.V[6 * a + k] * exp(b.lam[k] * DT) * b.Vi[6 * k + c]; }
            for (int k = 0; k < 6; k++) { double g = b.V[6 * a + k] * -expm1(b.lam[k] * DT); Bp[a] += g * b.Zp[k]; Ba[a] += g * b.Za[k]; }
            Ba[a] *= q.air;
        }
        lead = q.first ? 0 : q.start == 0 ? 30000 : 20;                                                // time for the chip to switch on, and for its filter
    }
    // junction t seconds after the last state but one, with what the model leaves out just after a jump (BUGS.md 6)
    double junction(double part_of_step) const {
        const Run& u = runs[run]; const Board& b = boards[u.board]; double j = x[0], since = (i - 1 + part_of_step - u.jump) * DT;
        if (part_of_step < 1) {
            double z[6], zs; j = 0;
            for (int k = 0; k < 6; k++) { z[k] = 0; for (int c = 0; c < 6; c++) z[k] += b.Vi[6 * k + c] * old[c];
                zs = b.Zp[k] * power + b.Za[k] * u.air; j += b.V[k] * (zs + (z[k] - zs) * exp(b.lam[k] * DT * part_of_step)); }
        }
        if (u.jump >= 0 && since > 0) j += (u.second - before) * b.r_jc * missing[std::min<size_t>(missing.size() - 1, (size_t)(since * 1e6 + .5))];
        return j;
    }
    void heat() {
        const Run& u = runs[run]; const auto& p = profiles[u.profile]; power = p[part].watts; double y[6];
        if (u.jump >= 0 && i >= u.jump) { if (i == u.jump) before = power; power = u.second; }
        memcpy(old, x, sizeof x);
        for (int a = 0; a < 6; a++) { y[a] = Bp[a] * power + Ba[a]; for (int c = 0; c < 6; c++) y[a] += A[6 * a + c] * x[c]; }
        memcpy(x, y, sizeof x); i++;
        if (--left == 0 && part + 1 < p.size()) left = p[++part].steps;
    }
};

static uint64_t message(int kind, int a, int b) {
    uint64_t v = (uint64_t)kind << 32 | (uint64_t)(a & 0xFFFF) << 16 | (b & 0xFFFF); uint8_t c = 0xFF;
    for (int k = 39; k >= 0; k--) c = (c << 1) ^ (((c >> 7) ^ (v >> k & 1)) ? 7 : 0);
    return v << 8 | c;
}

static void worker(int lanes) {
    Farm farm; std::vector<Lane> lane(LANES); Mask rst{}, none{}, bit[48], pin[5] = {}; int busy = 0;
    auto refill = [&](int l) { size_t n = next_run++; lane[l].run = -1; farm.used.set(l, false);
        if (n < order.size()) { lane[l].begin(order[n]); farm.used.set(l, true); busy++; } };
    for (int l = 0; l < lanes; l++) refill(l);
    while (busy) {
        for (int c = 0; c < SEND_AT; c++) farm.clock(c, rst, true, false, none);
        farm.pins(pin);
        memset(bit, 0, sizeof bit);
        farm.full_until = 0;
        for (int l = 0; l < LANES; l++) if (lane[l].run >= 0) {
            Lane& q = lane[l]; const Run& u = runs[q.run]; const Board& b = boards[u.board]; Result& r = q.r;
            bool on = pin[DRIVE_ON].get(l), done = false; r.steps++;
            uint64_t m = 0;
            if (q.age == 0) rst.set(l, false);                                                         // step 0: reset, until its last clock
            else if (q.age == 1) m = message(0xF4, u.limit, u.margin << 12 | (u.restart & 0xFFF));     // step 1: the settings
            else {
                int n = q.age - 2;                                                                     // readings sent before this one
                bool lead = n <= q.lead;                                                               // the board stands still. The case begins after that
                if (!lead) q.heat();
                double now = q.x[0], at_off = now;
                if (!lead && u.jump >= 0 && q.i > u.jump) now = q.junction(1);
#ifdef LATE_MESSAGE
                at_off = lead ? now : q.junction((STEP_CLOCKS - SEND_AT + 14.0) / STEP_CLOCKS);          // drive_on fell 14 clocks after the last tick
#endif
                if (now > r.hottest) r.hottest = now;
                r.pins = (r.pins ^ (on | pin[1].get(l) << 1 | pin[2].get(l) << 2 | pin[3].get(l) << 3 | pin[4].get(l) << 4)) * 1099511628211ull;
                if (pin[BAD_FRAME].get(l) && !(u.lost && q.i >= u.jump + 1 && q.i <= u.jump + 3)) { r.status = 5; done = true; }
                else if (q.was_on && !on) { r.status = n <= q.lead && !u.first ? 3 : at_off >= T_LIMIT ? 2 : 1; now = at_off; done = true; }
                else if (now >= T_LIMIT) { r.status = 2; done = true; }
                else if (!lead && q.i >= u.last) { r.status = q.was_on ? 0 : 4; done = true; }
                q.was_on |= on;
                r.step = (int32_t)q.i; r.junction = now;
                double w = q.power * b.gain + b.offset; if (w < 0 || q.power == 0) w = 0;
                int p = std::min(65535.0, floor(w * 64 + .5)), t = floor((q.x[5] + b.error) * 16 + .5);
                m = message(0xCA, p, t);
                if (u.lost && !lead && q.i == u.jump + 1) m ^= 1ull << 20;
            }
            for (int k = 0; k < 48; k++) bit[k].set(l, m >> (47 - k) & 1);
            q.age++;
            if (done || q.age == 1) farm.full_until = SEND_AT + 12;                                        // a chip is being reset
            if (done) { results[q.run] = r; total += r.steps; busy--; refill(l); rst.set(l, false); lane[l].age = lane[l].run >= 0 ? 1 : 0; }   // this step is the new run's reset
        }
        bool cs = true, sck = false; int k = 0;
        for (int c = SEND_AT; c < STEP_CLOCKS; c++) {                                                  // 2 MHz: 5 clocks per bit
            int d = c - SEND_AT;
            if (d == 0) cs = false;
            if (d >= 3 && d < 243) { k = (d - 3) / 5; int f = (d - 3) % 5; if (f == 0) sck = false; if (f == 2) sck = true; }
            if (d == 243) sck = false;
            if (d == 246) cs = true;
            if (c == RESET_ENDS) memset(rst.w, 0xFF, sizeof rst.w);
            farm.clock(c, rst, cs, sck, bit[k]);
        }
    }
}

template <class T> static std::vector<T> read(const std::string& f) {
    FILE* h = fopen(f.c_str(), "rb"); if (!h) { perror(f.c_str()); exit(1); }
    fseek(h, 0, SEEK_END); std::vector<T> v(ftell(h) / sizeof(T)); rewind(h);
    if (fread(v.data(), sizeof(T), v.size(), h) != v.size()) exit(1);
    fclose(h); return v;
}

int main(int argc, char** argv) {
    std::string dir = argv[1]; missing = read<double>(dir + "/missing.bin");
    boards = read<Board>(dir + "/boards.bin"); runs = read<Run>(dir + "/runs.bin"); results.resize(runs.size());
    FILE* h = fopen((dir + "/profiles.txt").c_str(), "r"); int n;
    while (fscanf(h, "%d", &n) == 1) { std::vector<Segment> p(n); for (auto& s : p) if (fscanf(h, "%lf %ld", &s.watts, &s.steps) != 2) return 1; profiles.push_back(p); }
    fclose(h);
    for (size_t k = 0; k < runs.size(); k++) order.push_back(k);
    std::stable_sort(order.begin(), order.end(), [](int a, int b) { return runs[a].last - runs[a].first > runs[b].last - runs[b].first; });
    int threads = argc > 3 ? atoi(argv[3]) : 4, share = std::min<int>(LANES, (runs.size() + threads - 1) / threads);
    std::vector<std::thread> t; for (int k = 0; k < threads; k++) t.emplace_back(worker, share);
    for (auto& q : t) q.join();
    h = fopen(argv[2], "wb"); fwrite(results.data(), sizeof(Result), results.size(), h); fclose(h);
    printf("%zu runs, %lld steps of 100 us, %lld clocks\n", runs.size(), (long long)total, (long long)total * STEP_CLOCKS);
}
