# alsa_gain_node

## Description

ROS2 node for monitoring and controlling ALSA mixer volume levels. This node publishes the current gain (volume) and mute status of an ALSA mixer control at a regular interval and responds to requests to change the gain or mute state.

## Publishers

| Topic | Message Type | Description |
|-------|--------------|-------------|
| `alsa_gain` | `alsa_gain_msgs/msg/AlsaGain` | Publishes the current volume percentage |
| `alsa_mute` | `alsa_gain_msgs/msg/AlsaMute` | Publishes the current mute status |

Both are published every `publish_period` seconds, and whenever either changes. They are reliable
and transient local, with a depth of 1: a subscriber that is also transient local gets the last
message as soon as it connects. Any other subscriber, such as one with the default QoS, gets the
next one.

## Subscribers

| Topic | Message Type | Description |
|-------|--------------|-------------|
| `alsa_gain_set` | `alsa_gain_msgs/msg/AlsaGain` | Receives requests to set the volume percentage, which leave the mute status alone |
| `alsa_mute_set` | `alsa_gain_msgs/msg/AlsaMute` | Receives requests to set the mute status, which leave the volume alone |

## Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `control` | string | `"auto"` | Name of the ALSA mixer control to monitor/control, `Name,index` for one of several controls of one name: `Capture,1` for what `amixer` reports as `'Capture',1` (see [below](#controls-with-the-same-name)), or `"auto"` (or empty) to choose the device's main volume control (see below) |
| `device` | string | `"default"` | Name of the [mixer device](#mixer-devices) that has the control, such as `default` or `hw:CARD=PCH`. If it cannot be opened, the node logs the mixer devices it finds |
| `publish_period` | double or integer | `5.0` | Seconds between publications of the gain and mute status, which are also published whenever they change. Must be positive |

## Example Usage

```bash
# Run with default parameters (main volume control, e.g. Master or Speaker, on default device)
ros2 run alsa_gain alsa_gain

# Run with custom mixer control
ros2 run alsa_gain alsa_gain --ros-args \
  -p control:="PCM"

# Run with custom device, publishing every 2 seconds
ros2 run alsa_gain alsa_gain --ros-args \
  -p device:="hw:0" \
  -p publish_period:=2.0
```

## Mixer devices

In these docs, a *mixer device* is an ALSA control (CTL) device: the device, usually a whole sound
card, whose mixer controls set volumes and mute states. ALSA's mixer interface opens it by name,
as `amixer -D <device>` does. The name can be:

- `default`, normally the default sound card;
- a card, by number or name, such as `hw:0` or `hw:CARD=PCH`;
- a device defined as `ctl.<name>` in your ALSA configuration, given as `<name>`.

A mixer device is not a PCM device, which plays or records sound. A PCM name such as
`hw:CARD=PCH,DEV=0` cannot be used for `device`: use its card, `hw:CARD=PCH`.

A *mixer control* is one of the named controls on a mixer device, such as `Master` or `Capture`,
which can have a volume, a mute switch or both. ALSA calls these simple mixer controls.

## Muted

`muted` is the control's switch. For a playback control, such as `Master`, that is its mute
switch. A capture control, such as `Capture` or a USB mike's `Mic`, has a capture switch
instead, which turns recording on and off: the node reports it as muted when it is off on every
channel (`amixer` shows `[off]`), and a request on `alsa_mute_set` with `muted` true turns
recording off, false on. A control with neither switch is reported as unmuted, with a warning, and a request cannot
mute it.

## Controls with the same name

A device can have several controls of one name, told apart by an index, such as two `Capture`
controls for a card's two recording paths. ALSA names such a control by its name **and** its
index: `amixer` and [`list_controls`](../Scripts/list_controls.md) write the pair as
`'Capture',1`, the name in quotes followed by the index.

alsa_gain combines the two into one string, `Name,index`: **where `amixer` reports
`'Capture',1`, use `Capture,1`**. This one string is what the `control` parameter takes, what
the node publishes in `control`, and what a request on `alsa_gain_set` or `alsa_mute_set` gives.

| `amixer` / `list_controls` | alsa_gain `control` | Control |
|---|---|---|
| `'Master',0` (or `'Master'`) | `Master` | the only control named Master |
| `'Capture',0` | `Capture` (or `Capture,0`) | the first control named Capture |
| `'Capture',1` | `Capture,1` | the second control named Capture |
| `'Input Source',1` | `Input Source,1` | the second control named Input Source |

- A name without `,index` is index 0, so `Capture` and `Capture,0` are the same control.
- The node publishes index 0 as the name alone (`Capture`), and any other index as
  `Name,index` (`Capture,1`).
- The node also accepts the quoted form `'Capture',1` in a request, or in a parameter file as
  a YAML string (`control: "'Capture',1"`), but not with `-p` on the command line: ROS reads
  `-p` values as YAML, and `'Capture',1` is not valid YAML, so the node fails to start. Use
  `Capture,1` there.

```bash
ros2 run alsa_gain alsa_gain --ros-args -p device:=hw:CARD=PCH -p control:=Capture,1
# A name with spaces: the shell's quotes go around the whole value
ros2 run alsa_gain alsa_gain --ros-args -p device:=hw:CARD=PCH -p control:='Input Source,1'
```

## Choosing the control automatically

With `control` set to `"auto"`, the node chooses the control when it opens the device:

1. the first of `Master`, `Speaker`, `PCM` and `Headphone` that the device has with a volume, and
   not only a mute switch;
2. otherwise, the first control with a playback volume;
3. otherwise, `Capture`, if it has a volume;
4. otherwise, the first control with a capture volume, such as a capture-only `softvol` control;
5. otherwise, the first control with any volume, such as a mike boost.

The node logs the control chosen and the device's controls. To see every device's controls,
and which one the node would choose, run [`list_controls`](../Scripts/list_controls.md)
(or `amixer -D <device> scontrols` for one device). The published `control` is the name chosen.

## Notes

- The node will only respond to `alsa_gain_set` and `alsa_mute_set` messages that match the configured `device`, and whose `control` is the node's control, with its index if it has one. So with `control` `"auto"`, a request may name `"auto"` (or leave it empty), or the control chosen. It logs a request that doesn't match, at most once every 5 seconds
- A gain request's `percent` is one value for every channel, or a value per channel, each 0 to 100. The node ignores, with a warning, a request with another number of values (or none) or a value out of range
- Volume changes are only applied if they differ from the current value to minimize ALSA calls
- If the device or control cannot be opened, or fails later, such as when a USB sound card is unplugged, the node logs why and exits with status 1
- Each publication is logged at DEBUG; run with `--ros-args --log-level alsa_gain_node:=debug` to see them
- The node uses a separate thread to monitor mixer events and can publish changes immediately when they occur. It also reads the control again shortly after a change and before each periodic publication, since a sound server does not always report every channel's change
