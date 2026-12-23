# alsa_gain

Reporting and setting the gain of ALSA sound devices from ROS 2, on Linux.

## Packages

| Package | Description |
|---|---|
| [`alsa_gain`](alsa_gain/README.md) | Node that reports and sets the gain of audio sources and sinks through ALSA mixer controls, and scripts for setting up a mike's gain |
| `alsa_gain_msgs` | Messages for `alsa_gain` |

These packages came from [audio2](https://github.com/rkent/audio2), which streams, plays and
captures audio in ROS 2, and still uses them in its demos and guides. They do not depend on
audio2.

## Licenses

Both packages are Apache-2.0.
