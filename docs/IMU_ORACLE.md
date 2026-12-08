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
