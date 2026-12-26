# SPDX-License-Identifier: Apache-2.0
"""ThermaGuard through the Tiny Tapeout pins. Runs on the Verilog and, with GATES=yes, on the finished gates.

Short on purpose: about 6 ms of chip time. Switching on takes 1.6384 s, which is 16 million clocks. That is
tested by ../run_tiny_tapeout.sh, on the wrapper and on the gates.
"""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

CS, MOSI, SCK = 1 << 0, 1 << 1, 1 << 3
DRIVE_ON, TOO_HOT, NO_DATA, BAD_FRAME, CLIPPED = (1 << k for k in range(5))
READING, SETTINGS = 0xCA, 0xF4


def message(kind, a, b):
    crc, body = 0xFF, bytes([kind]) + (a & 0xFFFF).to_bytes(2, "big") + (b & 0xFFFF).to_bytes(2, "big")
    for byte in body:
        crc ^= byte
        for _ in range(8):
            crc = (crc << 1 ^ 0x07 if crc & 0x80 else crc << 1) & 0xFF
    return int.from_bytes(body + bytes([crc]), "big")


async def send(dut, word, other=0):
    """48 bits, SPI mode 0, 2 MHz. "other": noise on the input pins that must not matter."""
    dut.ui_in.value = other
    await Timer(251, "ns")
    for k in range(47, -1, -1):
        bit = MOSI if word >> k & 1 else 0
        dut.ui_in.value = other | bit
        await Timer(250, "ns")
        dut.ui_in.value = other | bit | SCK
        await Timer(250, "ns")
    dut.ui_in.value = other
    await Timer(250, "ns")
    dut.ui_in.value = other | CS
    await Timer(1000, "ns")


def pins(dut):
    assert int(dut.uio_oe.value) == 0 and int(dut.uio_out.value) == 0, "the two-way pins must stay inputs"
    return int(dut.uo_out.value)


@cocotb.test()
async def through_the_pins(dut):
    reading = lambda watts, c: message(READING, round(watts * 64), round(c * 16))
    dut.ena.value, dut.uio_in.value, dut.ui_in.value = 1, 0, CS
    dut.clk.value, dut.rst_n.value = 0, 0
    await Timer(500, "ns")
    assert pins(dut) == NO_DATA, "a low rst_n must be a reset, even before the first clock"

    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())            # 10 MHz
    await ClockCycles(dut.clk, 20)
    assert pins(dut) == NO_DATA, "still in reset"
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 20)
    assert pins(dut) == NO_DATA, "awake, but no reading yet"

    await send(dut, reading(10, 60))
    await ClockCycles(dut.clk, 1100)                                      # the chip's next step
    assert pins(dut) == 0, "a good reading ends no_data. drive_on has to wait 1.6 s"

    await send(dut, reading(10, 60) ^ 0x10000)
    assert pins(dut) & BAD_FRAME, "a wrong bit must be noticed"
    await send(dut, reading(10, 60), other=0xF4)                          # the unused input pins are high
    assert not pins(dut) & BAD_FRAME, "a good message clears bad_frame, whatever the unused pins do"

    await send(dut, message(SETTINGS, 176 * 64, 5 << 12 | 360))
    assert pins(dut) & BAD_FRAME, "a limit above 175 C must be refused"
    await send(dut, message(SETTINGS, 150 * 64, 5 << 12 | 360))
    assert not pins(dut) & BAD_FRAME, "150 C is a good limit"

    await send(dut, message(READING, 0xFFFF, 60 * 16))
    await ClockCycles(dut.clk, 1100)
    assert pins(dut) & CLIPPED, "a power reading at its top must be shown"

    await ClockCycles(dut.clk, 2100)
    assert pins(dut) & NO_DATA, "two steps without a reading"

    dut.uio_in.value, dut.ena.value = 0xFF, 0
    await send(dut, reading(10, 60))
    await ClockCycles(dut.clk, 1100)
    assert not pins(dut) & NO_DATA, "neither ena nor the two-way pins do anything"

    await Timer(37, "ns")
    dut.rst_n.value = 0
    await Timer(20, "ns")
    assert pins(dut) == NO_DATA, "a reset works at once, between two clock edges"
