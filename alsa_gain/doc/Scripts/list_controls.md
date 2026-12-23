# list_controls

## Description

Lists the ALSA [mixer devices](../Nodes/alsa_gain_node.md#mixer-devices) and their mixer
controls, with each control's state, to find the `device` and `control` to give
`alsa_gain_node`. It only reads the controls: it changes nothing.

Without `-D`, it lists `default` and each card's `hw:CARD=<id>`, with the card's name. For each
control it shows:

- its volume, in percent: `playback`, `capture`, or `volume` for a control that is neither
  (such as a mike boost). One value when every channel has the same volume, else a value per
  channel;
- its switch: `muted` or `unmuted` for playback, `capture on` or `capture off` for capture;
- an enumerated control's value and its choices, such as an input source;
- `<- auto`: the control `alsa_gain_node` chooses with `control:=auto` (see
  [Choosing the control automatically](../Nodes/alsa_gain_node.md#choosing-the-control-automatically)).

Control names are quoted as `amixer` writes them, since many have spaces, such as
`'Input Source'`. A device may have several controls of one name, with different indexes. Those
are listed with the index after the quotes, such as `'Capture',0` and `'Capture',1`, which
`amixer sget` takes as they are.

`alsa_gain_node` combines name and index into one string, `Name,index`, without the quotes:
**for `'Capture',1` here, give the node `Capture,1`**, and for `'Input Source',1`,
`Input Source,1`. A name listed without an index, such as `'Master'`, is just `Master`. See
[Controls with the same name](../Nodes/alsa_gain_node.md#controls-with-the-same-name).

A device defined as `ctl.<name>` in your ALSA configuration is not found by itself: list it
with `-D <name>`.

## Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `-D`, `--device` | `default` and every card | Mixer device to list, such as `default` or `hw:CARD=PCH`. May be given more than once. It exits with status 1 if one of them cannot be opened |

## Example Usage

```bash
# Every mixer device
ros2 run alsa_gain list_controls

# One card
ros2 run alsa_gain list_controls -D hw:CARD=Mini
```

The output, on a laptop with a USB mike:

```
default
  'IEC958',0  unmuted
  'IEC958',1  unmuted

hw:CARD=Mini  (Razer Seiren Mini)
  'Mic'  capture 68%, capture on  <- auto

hw:CARD=sofhdadsp  (sof-hda-dsp)
  'Master'               playback 100%, unmuted  <- auto
  'Headphone'            playback 98%, muted
  'Headphone Mic Boost'  volume 100%
  'Speaker'              playback 93%, unmuted
  'Capture',0            capture 100%, capture on
  'Capture',1            capture 0%, capture off
  'Input Source',0       Headset Mic (of Headset Mic, Headphone Mic)
```

Then, to report the mike's gain:

```bash
ros2 run alsa_gain alsa_gain --ros-args -p device:=hw:CARD=Mini -p control:=Mic
```
