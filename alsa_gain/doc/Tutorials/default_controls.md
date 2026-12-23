# Tutorial: the default playback and capture controls

This tutorial uses `alsa_gain` to read and set the volume of your computer's speakers and the gain
of its microphone from ROS 2. It assumes that you know ROS 2, but not ALSA, and it introduces the
ALSA tools as they are needed.

It starts from a standard Ubuntu desktop, with no changes to its sound setup. The output shown is
from a laptop with Ubuntu 24.04 and ROS 2 Jazzy. Your volumes, and the names of your sound cards,
will differ.

## 1. A little background

**ALSA** is the part of Linux that drives sound cards. Each card has **mixer controls**: named
settings such as `Master` or `Capture`. A control can have a volume, an on/off switch, or both.

- A **playback** control sets how loud sound is played. Its switch mutes it.
- A **capture** control sets the gain of recording, such as from a mike. Its switch turns
  recording on and off.

On a desktop, programs do not normally use the card directly. A **sound server**, PipeWire on
current Ubuntu, runs the cards and mixes the sound of all programs. ALSA programs reach it through
a device named **`default`**, which has just two controls:

| Control | What it sets |
|---|---|
| `Master` | The volume of the output chosen in the desktop's sound settings |
| `Capture` | The gain of the input chosen in the desktop's sound settings |

These are the same volumes that the desktop's sound settings show. This tutorial uses only them.

## 2. Look at the controls with ALSA's own tools

The tools are in the `alsa-utils` package. Ubuntu desktop normally has it already:

```bash
sudo apt install alsa-utils
```

`amixer` shows and sets mixer controls. By itself, it shows those of `default`:

```bash
amixer
```

```
Simple mixer control 'Master',0
  Capabilities: pvolume pswitch pswitch-joined
  Playback channels: Front Left - Front Right
  Limits: Playback 0 - 65536
  Mono:
  Front Left: Playback 26214 [40%] [on]
  Front Right: Playback 26214 [40%] [on]
Simple mixer control 'Capture',0
  Capabilities: cvolume cswitch cswitch-joined
  Capture channels: Front Left - Front Right
  Limits: Capture 0 - 65536
  Front Left: Capture 65536 [100%] [on]
  Front Right: Capture 65536 [100%] [on]
```

The parts to read are the control's name in quotes, and each channel's volume and switch. Here the
speakers are at 40% and not muted, and the mike is at 100% and recording. **Note your own values**,
to restore them at the end.

If you see many more controls than these two, `default` is a sound card and not a sound server.
The tutorial still works if the card has `Master` and `Capture` controls.

`alsamixer` shows the same controls as sliders in the terminal. **F3** shows the playback controls
and **F4** the capture controls, the up and down arrows change the volume, **M** mutes playback,
**Space** switches capture on and off, and **Esc** quits.

Check that you can hear something. Set a moderate volume first:

```bash
amixer sset Master 30%
speaker-test -c 2 -t wav -l 1
```

A voice says "Front Left" and "Front Right". If you hear nothing, check that the right output is
chosen in the desktop's sound settings, and that `Master` shows `[on]`.

## 3. Install alsa_gain

Build it from source in a ROS 2 workspace:

```bash
source /opt/ros/jazzy/setup.bash     # or your ROS 2 distribution
mkdir -p ~/ros2_ws/src
cd ~/ros2_ws/src
git clone https://github.com/rkent/alsa_gain.git
cd ..
rosdep install --from-paths src --ignore-src -y
colcon build --packages-up-to alsa_gain
source install/setup.bash
```

The next sections use several terminals. In each new one, run
`source ~/ros2_ws/install/setup.bash` first.

`list_controls` lists every device's controls in a shorter form than `amixer`:

```bash
ros2 run alsa_gain list_controls
```

```
default
  'Master'   playback 40%, unmuted  <- auto
  'Capture'  capture 100%, capture on

hw:CARD=PCH  (HDA Intel PCH)
  'Master'              playback 64%, unmuted  <- auto
  'Headphone'           muted
  'Speaker'             unmuted
  ...
```

`default` comes first. `<- auto` marks the control that the node uses if you don't name one. The
`hw:` devices after it are the sound cards themselves, which the sound server is managing for you.
Leave those alone for now. Their percentages use a different scale, so they don't match those of
`default`.

## 4. Playback: read and set the speaker volume

**Terminal 1**: start the node. With no parameters, it uses `Master` on `default`:

```bash
ros2 run alsa_gain alsa_gain
```

```
[INFO] [alsa_gain_node]: Using mixer control=auto, device=default
[INFO] [alsa_gain_node]: Chose control 'Master' on device 'default' from ['Master', 'Capture']
[INFO] [alsa_gain_node]: Monitoring 'Master' control on device 'default'.
```

**Terminal 2**: watch the volume. The node publishes it every 5 seconds, and whenever it changes:

```bash
ros2 topic echo /alsa_gain
```

```
control: Master
device: default
percent:
- 30
- 30
---
```

`percent` has one value per channel, here left and right. Change the volume with the desktop's
volume slider or keys, and a new message appears at once.

**Terminal 3**: set the volume, by publishing the same type of message to `/alsa_gain_set`:

```bash
ros2 topic pub --once /alsa_gain_set alsa_gain_msgs/msg/AlsaGain \
  "{control: Master, device: default, percent: [25]}"
```

Terminal 2 shows the new volume, and so do `amixer sget Master` and the desktop's volume slider.
Run `speaker-test -c 2 -t wav -l 1` again to hear the difference.

One value in `percent` sets every channel. Give one per channel to set them separately:

```bash
ros2 topic pub --once /alsa_gain_set alsa_gain_msgs/msg/AlsaGain \
  "{control: Master, device: default, percent: [20, 30]}"
```

Muting has a message and topics of its own. The node publishes the mute state on `/alsa_mute`, and
sets it from requests on `/alsa_mute_set`:

```bash
ros2 topic pub --once /alsa_mute_set alsa_gain_msgs/msg/AlsaMute \
  "{control: Master, device: default, muted: true}"
```

Muting leaves the volume alone, and setting the volume of a muted control leaves it muted. To see
the mute state:

```bash
ros2 topic echo --once /alsa_mute
```

```
control: Master
device: default
muted: true
---
```

Publish the request again with `muted: false` to unmute.

> **`device` and `control` must match the node's.** The node ignores requests for another device or
> control. If nothing happens, look for `Ignoring a request` in the node's terminal: leaving out
> `device` has this effect.

## 5. Capture: read and set the mike gain

A node handles one control, so the mike needs a second node. **Terminal 4**: start it with
`control` set to `Capture`, in a namespace of its own to keep its topics apart from the first
node's:

```bash
ros2 run alsa_gain alsa_gain --ros-args -r __ns:=/mic -p control:=Capture
```

Its topics are `/mic/alsa_gain` and `/mic/alsa_gain_set`, and `/mic/alsa_mute` and
`/mic/alsa_mute_set`:

```bash
ros2 topic echo --once /mic/alsa_gain
```

```
control: Capture
device: default
percent:
- 100
- 100
---
```

### See the mike's level

To choose a gain, you need to see what the mike records. `level_meter` shows it as you speak:

```bash
ros2 run alsa_gain level_meter
```

```
ch1  RMS  -26.7  peak  -15.4  [######################-------|----------]  hold  -15.4
ch2  RMS  -25.5  peak  -14.7  [#######################------|----------]  hold  -14.7
```

Levels are in **dBFS**, decibels relative to the loudest sound that can be recorded. 0 is that
maximum, and quieter sounds are negative. **RMS** is the average loudness, and **peak** the loudest
moment. If a peak reaches 0, the meter shows **CLIP**: the sound was too loud for the gain and is
distorted.

### Set the gain

Leave the meter running, and set the gain from another terminal:

```bash
ros2 topic pub --once /mic/alsa_gain_set alsa_gain_msgs/msg/AlsaGain \
  "{control: Capture, device: default, percent: [50]}"
```

The meter drops. Try several values while making the sound that you are interested in, such as
speaking at your normal distance from the mike. Typically, you want a gain that puts the **RMS**
level of that sound at around -18 to -12 dBFS, without clipping. Peaks are well above the RMS level,
so if the meter shows CLIP, lower the gain, even if the RMS level is then below that range. More
gain than you need also raises the background noise.

You can also set the gain with `alsamixer`, which is quicker for trying values, since each key press
takes effect at once. With the meter still running, open `alsamixer` on the capture controls in
another terminal:

```bash
alsamixer -V capture
```

It shows one slider, `Capture`. Use these keys:

| Key | What it does |
|---|---|
| Up and down arrows | Change the gain by a small step |
| **1** to **9** | Set the gain to 10% to 90% |
| **Space** | Turn recording off or on |
| **Esc** | Quit, keeping the gain |

Watch the meter as you change the gain. This is the same control that the node uses, so the node
publishes the gain you set here on `/mic/alsa_gain`.

The default is not always a good value. On the laptop used here, the mike started at 100%, where
even room sound clipped. At 50% it was about 17 dB lower.

### Turn the mike off

For a capture control, `muted` means that recording is off:

```bash
ros2 topic pub --once /mic/alsa_mute_set alsa_gain_msgs/msg/AlsaMute \
  "{control: Capture, device: default, muted: true}"
```

The meter falls to silence, shown as `-inf`. Programs can still record, but get only silence.
Publish it again with `muted: false` to turn the mike back on, then stop the meter with Ctrl+C.

### Listen to the result

`arecord` and `aplay` record and play a sound file. Record five seconds of speech and play it back:

```bash
arecord -f cd -d 5 /tmp/test.wav
aplay /tmp/test.wav
```

## 6. Put things back

Stop the nodes with Ctrl+C. The volumes stay as you last set them, so restore the values you noted
in section 2, for example:

```bash
amixer sset Master 40% unmute
amixer sset Capture 100% cap
```

`cap` turns capture on, as `unmute` does for playback.

## If something goes wrong

| Symptom | Likely cause |
|---|---|
| `Invalid control '...' for device 'default'` and the node exits | The device has no control of that name. The next line of the log lists those it has. |
| `Cannot open the mixer of device '...'` and the node exits | The device name is wrong. The log lists the devices found. |
| `Ignoring a request for control '...' on device '...'` | `device` or `control` in the request doesn't match the node's, which the message also gives. |
| A request has no effect, and the node logs nothing | The request went to the other node's topic. |
| `Ignoring the request: volume ... is not between 0 and 100 percent` | `percent` is out of range. |
| The volume changes, but on the wrong speakers or mike | `default` follows the desktop's sound settings. Choose the output or input there. |

## Learn more

- [A sound card's own controls](sound_card_controls.md): the next tutorial, on using ALSA directly,
  without a sound server, such as on a robot
- [alsa_gain_node](../Nodes/alsa_gain_node.md): all of the node's parameters, and how it chooses a
  control
- [list_controls](../Scripts/list_controls.md) and [level_meter](../Scripts/level_meter.md)
