<!---
This file is used to generate the Tiny Tapeout datasheet.
-->

## How it works

ThermaGuard works out the junction temperature of a power MOSFET, which can't be measured directly, and switches the MOSFET off before it gets too hot.

- Another chip measures the MOSFET's power and its heatsink temperature, and sends them over a serial input about every 100 µs.
- A thermal filter with four sections estimates the junction temperature. Its constants are for one part, the Vishay IRFZ44 on a Wakefield 647 heatsink.
- The chip adds a safety margin to the junction's rise above the heatsink. At 141.5 °C (cautious) it switches off. The sender can change the limit, the margin and the restart temperature.
- It stays off for at least 1.6 s. It also switches off when readings are missing, and during a reset.

It has only been tested in simulation.

## How to test

The clock must be **10 MHz**, because the chip counts its own 100 µs steps.

1. Reset the chip. `drive_on` is 0 and `no_data` is 1.
2. Send readings over SPI (mode 0, highest bit first, up to 2 MHz, 48 bits per message): `0xCA`, power in 1/64 W (16 bits), heatsink in 1/16 °C (16 bits, signed), CRC-8 (polynomial 0x07, start 0xFF). Example, 10 W and 60 °C: `CA 02 80 03 C0 ED`.
3. `no_data` goes to 0 after the first one. After 1.64 s of good readings `drive_on` goes to 1.
4. Send 300 W (`CA 4B 00 03 C0 DB`) again and again: `drive_on` goes to 0 and `too_hot` to 1 within a few milliseconds.

## External hardware

A microcontroller that measures power and heatsink temperature. A gate driver with a resistor that pulls the MOSFET's gate down, so that it stays off while the chip has no power.
