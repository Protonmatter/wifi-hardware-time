# B13.1 • Computed deadline range

18 December 2026. Amendment written during the first series before testing the revised reader. The [caller protocol](EXPERIMENT-B13.1.md) and targets remain frozen.

## Counterexample

Counter inputs and UTC outputs must fit unsigned 64 bits. A deadline is a derived integer. A valid anchor 4,096 ns below the largest coordinate can have an expiry later than the largest counter value. An offset of −1 s keeps the resulting UTC in range. B12 accepts the publication. The initial reader narrows the derived deadline in both lookup and validation. A correct implementation must retain the exact comparison even when the last representable event is valid.

## Revision and acceptance

Retain the first build and its evidence as development data. Reproduce the failure on its native binary, then compare the original integers for expiry in both operations, without truncation or saturation. Keep the same bound, timing wrapper, setup, acceptance criteria and immutable Python outputs. Reduce argument handling and temporary integers on the native path where the full input range remains covered. Verify exact division for large fractions and split intervals, overflow boundaries, first-invalid age and the final representable event. Test reference ownership on exceptions. Rerun the full controlled trial and report both builds separately. Acceptance refers to the corrected build alone. A histogram from the first build cannot qualify the revision.

Both trials run on one host at different times. Compare each build with its own contemporaneous Python arm. Do not attribute differences between trials solely to source changes. A second series is required to check the revised binary. Never pool attempts or retune the release thresholds.
