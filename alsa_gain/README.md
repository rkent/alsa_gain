# alsa_gain

Tools for the gain of ALSA sound devices on Linux: a ROS node that reports and sets a mixer
control's volume and mute state, a script that lists the mixer controls, and two scripts for
setting up a mike.

| Executable | What it does |
|---|---|
| [`alsa_gain`](doc/Nodes/alsa_gain_node.md) | Runs `alsa_gain_node`. It publishes a mixer control's volume on `alsa_gain` and its mute state on `alsa_mute`, every `publish_period` seconds and whenever they change, and sets them from requests on `alsa_gain_set` and `alsa_mute_set`. The messages are `AlsaGain` and `AlsaMute`, from `alsa_gain_msgs`. |
| [`list_controls`](doc/Scripts/list_controls.md) | Lists the mixer devices and their controls, with each control's volume and switches, and marks the one the node chooses with `control:=auto`. |
| [`level_meter`](doc/Scripts/level_meter.md) | Shows a capture device's level in dBFS as you speak, to help set a mike's gain. |
| [`reset_control`](doc/Scripts/reset_control.md) | Replaces an ALSA user control, such as a `softvol` control, after its configuration changes. |

For example, to report the main volume control of the default
[mixer device](doc/Nodes/alsa_gain_node.md#mixer-devices):

```bash
ros2 run alsa_gain alsa_gain
ros2 topic echo /alsa_gain
```

[`audio2`](https://github.com/rkent/audio2)'s `alsa_gain.launch.py` reports a control's gain and mute state once, after optionally setting them.

New to ALSA? Start with the tutorials:

1. [The default playback and capture controls](doc/Tutorials/default_controls.md), on a standard
   Ubuntu desktop
2. [A sound card's own controls](doc/Tutorials/sound_card_controls.md), without a sound server, such
   as on a robot

## Installing

The package is Linux-only. It needs pyalsaaudio (`python3-alsaaudio`), and `alsa-utils` for
`reset_control`. rosdep installs both:

```bash
rosdep install --from-paths src --ignore-src -y
colcon build --packages-up-to alsa_gain
```

This works on Ubuntu and Debian. RHEL, and Fedora after 41, have no `python3-alsaaudio` package, so
there will be no binary (RPM) packages of `alsa_gain` for them. To build it there, install
[pyalsaaudio](https://github.com/larsimmisch/pyalsaaudio) with pip, and have rosdep skip it:

```bash
python3 -m pip install pyalsaaudio
rosdep install --from-paths src --ignore-src -y --skip-keys python3-alsaaudio
```

For setting up ALSA devices and their gain controls, see `audio2`'s
[Linux audio](https://github.com/rkent/audio2/blob/main/audio2/doc/linux_audio.md) and [ALSA configuration](https://github.com/rkent/audio2/blob/main/audio2/doc/alsa_config.md)
guides.
