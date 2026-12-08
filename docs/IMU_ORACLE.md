# Independent gravity-vector qualification

`tests/imu_orientation_oracle.py` compiles the real C gravity filter as a host
shared library and checks it against a separate double-precision quaternion
implementation. The oracle accumulates body-to-world quaternion rotations and
derives the expected gravity vector from the rotation matrix. The production
filter uses the inverse Rodrigues rotation of body gravity; the comparison does
not duplicate that implementation.

Run it explicitly from a combined checkout containing the gravity-vector filter:

```sh
python tests/imu_orientation_oracle.py --output build/imu-quaternion-oracle.json
```

It is an optional host numerical check, not another CI job. A host C compiler
with shared-library support is required. `--source` can select a different
firmware/main directory; the exact C/header SHA-256 values and compiler identity
are recorded in the result. The compiled structure size is checked before
calling through ctypes.

The deterministic trajectory has 20,000 samples, arbitrary simultaneous body
rates up to ±250 degrees/second per axis, and varying intervals of 5–40 ms.
Every 1,000-sample segment includes 250 deliberately false 2g accelerometer
observations, for 5,000 untrusted samples in the default run. The angular error
gate is 0.03 degrees. This tests sign, cross-axis coupling, normalization and
rejection of clearly untrustworthy gravity while all three body axes move.

The recorded result for the corrective source is in
`docs/evidence/imu-003-quaternion-oracle.json`. It is numerical model evidence,
not a claim about physical QMI8658C axis orientation, sensor noise, temperature,
USB enumeration or the board's LED safety. Gyro Z is used in short-term tilt
propagation and remains an angular rate; no absolute heading is stored.

Gravity cannot resolve absolute yaw. Roll is ambiguous as gravity aligns with
the pitch axis, and linear acceleration whose magnitude remains near 1g can
still mislead the correction. Physical mounting, axis signs and dynamic sensor
behavior therefore remain separate commissioning observations.

## Recovery from an inverted estimate

The original gravity-vector correction normalized a weighted linear blend of
predicted and measured gravity. If those directions are exactly opposite, the
blend remains parallel to the prediction whenever the correction gain is below
one half. All accepted normal sample intervals meet that condition. An actual
host-compiled reproduction stayed 180 degrees wrong after 1,500 trustworthy 1g
updates over 30 seconds. Even an offset of one microradian remained 179.985
degrees wrong after five seconds.

The correction now applies the same trust-weighted complementary gain to the
angular separation along the shortest arc. For trustworthy stationary gravity,
angular error decays with the existing 0.92-second time constant across the full
sphere. Each correction is bounded by that gain times 180 degrees. Exactly
opposite directions do not determine a unique arc: the implementation chooses
a deterministic perpendicular using the least-aligned basis axis. This path is
a recovery convention, not a measurement of an unobserved physical rotation or
absolute heading. Nearly aligned vectors use a numerically stable linear step.

`tests/test_pocket_imu.c` covers 30 exact antipodal recoveries (six initial
directions at five intervals from 5 to 200 ms), six near-antipodal recoveries,
monotonic angular error, the step bound, unit normalization, 2g rejection,
half-trust weighting and the existing restart behavior after a timing gap.
An additional non-axis case checks float conditioning at the antipodal branch
boundary; both correction paths explicitly normalize their tangent.
The regression fails against the previous source and passes against the fix.
An inverted estimate recovers to 0.785 degrees error after five seconds, without
changing gyro propagation, the accelerometer trust formula or stored state.

The independent 20,000-step quaternion oracle was rerun against this correction:
maximum direction error was 0.000067675 degrees, below its unchanged 0.03-degree
gate. Before/after source hashes, sample observations, strict C host-test output,
sanitizer scope and the complete oracle result are preserved in
[`imu-003-antipodal-recovery.json`](evidence/imu-003-antipodal-recovery.json).

A separate specialist checked 2,000 partial-trust direction pairs, 300 arbitrary
antipodes and 3,000 non-axis cases around the antipodal fallback threshold against
a double-precision angular-contraction reference. That review exposed the need
to normalize the computed tangent even outside the fallback branch. With the
final exact C source, the largest boundary discrepancy was 0.000121595 degrees
and unit-norm error was below 0.000000101. The comparison, deterministic seed,
source hashes and worst-case vectors are retained in
[`imu-003-independent-step-review.json`](evidence/imu-003-independent-step-review.json).
