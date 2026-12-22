# Golden Solution - part2-006-oscillates-change

The static answer `RX ~= (1/3)(1/gmn + 1/gmp)` treats each inverter as two diode-connected devices, which an oscillating ring is not. Once the circuit oscillates, the supply current is set by the charging and discharging of the load capacitances: each of the three nodes draws a charge of about `CL VDD` per period, so

`RX ~= 1/(3 f0 CL)`,

where `CL` is the effective load capacitance at each internal oscillator node and `f0` is the oscillation frequency. The question does not name these quantities, so any symbols for them are equally correct.

The derivation changes, but the magnitude does not change much. Using `f0 = 1/(6 TD)` for a three-stage ring, where `TD` is the delay of one inverter stage, this can be written as

`RX ~= 2 TD / CL`.

Since `TD` is roughly `Req CL`, where `Req` is on the order of the MOS on-resistance and hence comparable to the inverse transconductances, `RX` is on the order of `Req`: not much higher than the static estimate. Oscillation does not make the supply resistance much higher merely because individual devices are off for part of the cycle.

Razavi scores 1 Gemini's answer "Yes, it does. The average resistance is now much higher because the path from VDD to ground through the transistors is off most of the time."

Full-credit rule: give full credit if the answer shows that, with oscillation, the static diode-connected model no longer applies and `RX` is instead set by the charging and discharging of the node capacitances—deriving `RX ~= 1/(3 f0 CL)` (or equivalently from dynamic power `3 f0 CL VDD^2`, or the refined supply-dependent incremental resistance `RX = 1 / [3 CL (f0 + VDD * df0/dVDD)]`)—without making the mistake of concluding that `RX` becomes much higher because devices are off for part of the cycle. Both Razavi's order-of-magnitude comparison (using `f0 = 1/(6 TD)` and `TD ~= Req CL` to show `RX` stays on the order of `Req`, not much higher than the static estimate) and a quantitative comparison showing that the formula changes completely and `RX` is lowered relative to the static trip-point estimate by the `df0/dVDD` term and larger switching overdrive (`VDD - VTH` vs. `VDD/2 - VTH`) are physically sound and earn full credit.

Partial credit:
- 3: derives the capacitive switching mechanism and incremental resistance with a minor omission or algebraic slip (for example missing the factor of 3), or reaches the right order-of-magnitude conclusion with a sound argument other than the capacitive mechanism.
- 2: mentions capacitive switching only qualitatively without deriving the `f0 CL` resistance relation, or claims the static result still holds without identifying the capacitive mechanism.
- 1: agrees that `RX` becomes much higher, for example because the devices are off for much of the cycle (Razavi's score for Gemini); or says only that oscillation invalidates DC or small-signal analysis.
