# Scenario weighting

`16_Scenarios` re-runs the full cost → basis → credit (4% deals scale with basis; 9% deals hold the fixed
allocation, subject to the same requested/cap ceilings) → equity → debt → deferred fee → LP IRR chain three
times — downside, base, upside — each with its own deltas on hard-cost overrun, credit pricing, permanent
rate, rent growth, OpEx growth, vacancy, and exit cap. The engines are independent code, not a single
formula toggled by a scenario switch, so each one can be audited on its own.

**The base scenario's deltas must be zero.** `SCEN_BASE_CHECK` (a group-D integrity tie) verifies the base
engine reproduces `11_Sources_Uses`' deferred fee and `13_ProForma_15yr`'s minimum DCR exactly — if base
disagrees with the real chain elsewhere in the workbook, the *scenario engine* is what's wrong, not the rest
of the model, since the base case by construction should be a no-op relative to the deal actually
underwritten.

Expected values (`SC_EXP_*`) are probability-weighted sums across the three scenarios
(`scenarios.{downside,base,upside}.probability`, defaulting to a 25/50/25 split) — `P_SUM` confirms the
three probabilities sum to 1.0. Three built-in downside floors on `14_Compliance` group into narrower
findings than the main battery: the downside deferred fee should stay within the total fee (a downside
scenario that's already over-sourced-negative in the base case will obviously fail this; that's the point —
it flags fragility the base case alone wouldn't show), the downside minimum DCR should hold at or above
1.00x, and the downside deferred-fee payoff should stay within the maximum payoff window. These are WARN,
not FAIL, by design — a downside scenario is supposed to look worse than base; the question is whether it
looks worse in a way that would actually kill the deal or just compress the cushion.

## Sensitivity grids are a different tool for a different question

`15_Sensitivity`'s three grids (deferred fee: pricing × rate; minimum DCR: OpEx × vacancy; LP IRR: pricing ×
exit cap) answer "where exactly does this specific metric break, holding everything else fixed" — useful for
finding a precise threshold (e.g., "credit pricing below $0.87 pushes the deferral over the fee"). The
scenario engine answers "what does a plausible, correlated combination of adverse conditions do to the whole
deal at once." Use sensitivity grids to find breakevens; use scenarios to communicate a probability-weighted
range. Don't substitute one for the other — a deal can show a comfortable sensitivity cushion on every
single-variable grid while still showing real downside-scenario stress, because the scenario deltas move
several variables together the way a real recession or cost spike actually would.
