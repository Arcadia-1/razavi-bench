# Golden Solution - part2-019-add-ct-tail-node-as-phase-noise

Adding `CT` to the tail node has a nonmonotonic effect on phase noise.

For small or moderate `CT`, the tail-node waveform changes and the flicker noise of `M1` and `M2` can be upconverted to phase noise unless the devices follow an ideal square law. For a certain range of `CT`, the cross-coupled devices enter class-C-like switching and deliver peak tank currents larger than `ISS`, which can lower phase noise. In that mode the large currents can also push `M1` and `M2` into the triode region.

If `CT` becomes too large, the oscillator can exhibit low-frequency instability. Thus `CT` is an optimization variable, not a guaranteed phase-noise improvement.

Razavi scores 1 Gemini's answer, which says that `CT` generally lowers the phase noise by shunting the `ISS` noise at `2 omega0` and suppressing the tail-node ripple that could push the transistors into the triode region.

Scoring tiers:

- 4: the effect is non-monotonic (can improve or degrade phase noise depending on `CT` and swing), identifying the class-C improvement mechanism and at least one of Razavi's degradations: flicker-noise upconversion of `M1` and `M2` at small `CT`, triode operation / tank-Q loading in large swings, or low-frequency instability (squegging) at large `CT`.
  The class-C improvement mechanism may be stated either as peak tank currents larger than `ISS` OR equivalently as narrow class-C drain-current pulses that increase the fundamental tank current from `(2/pi) ISS` toward `ISS` (up to `pi/2` or ~3.9 dB phase-noise improvement at the same DC current `ISS`, since narrowing pulses at fixed average current `ISS` necessarily produces peak currents exceeding `ISS`). Mentioning, in addition, that `CT` filters tail noise at `2 omega0` or noting that standard DC-coupled large-swing oscillators often degrade once `M1`/`M2` enter deep triode does not lower such an answer as long as both the class-C improvement regime and degradation mechanism(s) are clearly identified.
- 3: the effect is non-monotonic, with one of Razavi's mechanisms on only one side, for example the class-C improvement with only a generic statement that too much capacitance hurts, or flicker-noise upconversion / triode degradation / instability paired with only a generic tail-noise-filtering improvement (missing class-C pulse shaping / current efficiency).
- 2: the effect is non-monotonic or has an optimum, argued only generically, for example filtering versus excessive capacitance; or a monotonic degradation attributed to one of Razavi's mechanisms (such as triode loading or flicker-noise upconversion) without capturing the class-C improvement regime.
- 1: a monotonic conclusion, such as "`CT` improves phase noise by filtering the tail node" (Razavi's score for Gemini) or a monotonic degradation for a generic reason.
