# alsa_gain_node

## Description

ROS2 node for monitoring and controlling ALSA mixer volume levels. This node publishes the current gain (volume) and mute status of an ALSA mixer control at a regular interval and responds to requests to change the gain or mute state.

## Publishers

| Topic | Message Type | Description |
|-------|--------------|-------------|
| `alsa_gain` | `alsa_gain_msgs/msg/AlsaGain` | Publishes current volume percentage and mute status |

## Subscribers

| Topic | Message Type | Description |
|-------|--------------|-------------|
| `alsa_gain_set` | `alsa_gain_msgs/msg/AlsaGain` | Receives requests to set volume percentage or mute status |

## Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `control` | string | `"auto"` | Name of the ALSA mixer control to monitor/control, or `"auto"` (or empty) to choose the device's main volume control (see below) |
| `device` | string | `"default"` | Name of the [mixer device](#mixer-devices) that has the control, such as `default` or `hw:CARD=PCH`. If it cannot be opened, the node logs the mixer devices it finds |
| `publish_period` | double | `5.0` | Seconds between publications of the gain, which is also published whenever it changes. Must be positive |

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

## Choosing the control automatically

With `control` set to `"auto"`, the node chooses the control when it opens the device:

1. the first of `Master`, `Speaker`, `PCM`, `Headphone` and `Capture` that the device has;
2. otherwise, the first control with a playback volume;
3. otherwise, the first control with any volume, such as a capture-only `softvol` control.

The node logs the control chosen and the device's controls (list them yourself with
`amixer -D <device> scontrols`). The published `control` is the name chosen.

## Notes

- The node will only respond to `alsa_gain_set` messages that match the configured `device`, and whose `control` is the control's name or the configured `control`. So with `control` `"auto"`, a request may name `"auto"` (or leave it empty), or the control chosen
- A request's `percent` is empty to leave the volume alone, one value for every channel, or a value per channel, each 0 to 100. The node ignores, with a warning, a request with another number of values or a value out of range
- Volume changes are only applied if they differ from the current value to minimize ALSA calls
- If the device or control cannot be opened, the node logs why and exits with status 1
- Each publication is logged at DEBUG; run with `--ros-args --log-level alsa_gain_node:=debug` to see them
- The node uses a separate thread to monitor mixer events and can publish changes immediately when they occur
