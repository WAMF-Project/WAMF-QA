# Unmodified upstream player asset

`video-rtc.js` is byte-for-byte upstream go2rtc v1.10.0, commit
`e220416fd477324be6d4e85491b1b2903a8bf4ee`:
https://github.com/AlexxIT/go2rtc/blob/e220416fd477324be6d4e85491b1b2903a8bf4ee/www/video-rtc.js

SHA-256: `3fc4141c0a1540f02b13c9d3a23619ca3886a6d3f021ac8d7454f118796e88fa`.
The matching upstream MIT licence is included as `LICENSE`. The supervisor refuses
a player digest mismatch. This is an immutable QA vendor copy, not a fork;
instrumentation subclasses exported `VideoRTC` without altering its MSE policies.
Any future upgrade requires a separately reviewed pin/source/digest update.
