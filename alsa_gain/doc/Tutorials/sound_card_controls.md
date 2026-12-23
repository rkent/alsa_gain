# Tutorial: a sound card's own controls, without a sound server

The [first tutorial](default_controls.md) set volumes through the desktop's sound server. This one
uses ALSA directly: it turns the sound server off, and uses `alsa_gain` with the sound card's own
controls. It assumes that you have done the first tutorial, and have `alsa_gain` installed.

The output shown is from a laptop with Ubuntu 24.04, ROS 2 Jazzy, and a sound card named `PCH`. Use
your own card's name in its place.

## 1. Do you need a sound server?

A sound server, such as PipeWire, suits a desktop. It mixes the sound of many programs, follows
headphones as they are plugged in, and handles Bluetooth audio.

An embedded device, such as a robot, usually needs none of that. It has a fixed speaker and mike,
and a few programs that use them. There, you can use ALSA directly:

- There is less to run and to configure, and nothing else changes your volumes.
- Sound works without a user logged in, such as for nodes started at boot.
- You can set every control that the card has, and not only one volume each for playback and
  capture.

In exchange, you choose the card and set its controls yourself, and Bluetooth audio no longer works.

**On a desktop computer that you also use for other things, keep the sound server.** Turning it off
stops the sound of desktop programs that depend on it. You can still follow this tutorial there, and
turn it back on at the end.

## 2. Turn off PipeWire

First see if it is running:

```bash
systemctl --user status pipewire.service
```

If the unit is not found, as on many server and embedded systems, PipeWire is not installed. Skip to
section 3.

PipeWire is a set of services that belong to your user. Stop them, and *mask* them, so that nothing
starts them again. Use your normal user, without `sudo`:

```bash
systemctl --user mask --now pipewire.socket pipewire.service \
  pipewire-pulse.socket pipewire-pulse.service \
  wireplumber.service filter-chain.service
```

A warning about a unit that does not exist is harmless. Check that nothing is left. This should
print nothing:

```bash
ps -u $USER -o args | grep -E '[p]ipewire|[w]ireplumber'
```

This lasts through a reboot, but is only for your user. To turn PipeWire off for every user, which
includes the desktop's login screen, use this instead, and then reboot:

```bash
sudo systemctl --global mask pipewire.socket pipewire.service \
  pipewire-pulse.socket pipewire-pulse.service \
  wireplumber.service filter-chain.service
```

Older systems, such as Ubuntu 22.04, use PulseAudio in place of PipeWire. There, the units are
`pulseaudio.socket` and `pulseaudio.service`.

### Turn PipeWire on again

To go back, now or later:

```bash
systemctl --user unmask pipewire.socket pipewire.service \
  pipewire-pulse.socket pipewire-pulse.service \
  wireplumber.service filter-chain.service
systemctl --user start pipewire.socket pipewire-pulse.socket \
  pipewire.service pipewire-pulse.service wireplumber.service filter-chain.service
```

If you turned it off for every user, use this instead, and then reboot:

```bash
sudo systemctl --global unmask pipewire.socket pipewire.service \
  pipewire-pulse.socket pipewire-pulse.service \
  wireplumber.service filter-chain.service
```

Also remove `/etc/asound.conf`, if you create it in section 4.

## 3. Find your sound card

List the cards that can play, and those that can record:

```bash
aplay -l
arecord -l
```

```
card 0: PCH [HDA Intel PCH], device 0: ALC3229 Analog [ALC3229 Analog]
```

The card's name is the word after its number, here `PCH`. Use the name and not the number, which can
change when the computer restarts. The speaker and the mike may be on different cards, such as when
the mike is a USB one.

If no cards are listed, your user may not have access to them. This is common on systems without a
desktop. Add your user to the `audio` group, then log out and in again:

```bash
sudo usermod -aG audio $USER
```

ALSA refers to a card in two ways:

| Name | What it is | Used for |
|---|---|---|
| `hw:CARD=PCH` | The card's mixer controls | `alsa_gain`'s `device` |
| `plughw:CARD=PCH` | The card's sound, converted to the format that a program asks for | Playing and recording, such as with `aplay -D` |

Only one program at a time can play through `plughw`, and one can record. Another gets
`Device or resource busy`. The next section avoids this.

## 4. Make the card the default

ALSA programs use the device `default` if you don't name one. With PipeWire installed but turned off,
`default` still leads to PipeWire, and fails:

```
$ amixer
amixer: Mixer attach default error: Host is down
```

To make `default` your card, create the file `/etc/asound.conf` with these contents. If you already
have that file, look at what it contains first.

```
pcm.!default {
    type asym
    playback.pcm "sysdefault:CARD=PCH"
    capture.pcm "sysdefault:CARD=PCH"
}

ctl.!default {
    type hw
    card PCH
}
```

- `playback.pcm` is the card to play on, and `capture.pcm` the one to record from. They can be
  different cards.
- `ctl.!default` is the card whose controls are used by default, such as by `amixer`.
- `sysdefault` converts sound formats, as `plughw` does. On many cards, though not all, it also lets
  several programs play or record at once.

Then try it, with a moderate volume:

```bash
amixer sset Master 40% unmute
speaker-test -c 2 -t wav -l 1
```

If your card has no `Master` control, see the next section for those it has.

## 5. Look at the card's controls

```bash
ros2 run alsa_gain list_controls -D hw:CARD=PCH
```

```
hw:CARD=PCH  (HDA Intel PCH)
  'Master'              playback 40%, unmuted  <- auto
  'Headphone'           muted
  'Speaker'             unmuted
  'Bass Speaker'        playback 100%, unmuted
  'PCM'                 playback 99%
  'Front'               playback 100%
  'Mic'                 playback 0%, muted
  'Mic Boost'           volume 0%
  ...
  'Capture'             capture 100%, capture on
  'Internal Mic Boost'  volume 100%
  ...
```

Each card has its own set. A laptop's card has many, and a USB mike may have just one, named `Mic`.
Some common ones are:

| Control | What it sets |
|---|---|
| `Master` | The volume of the whole card |
| `Speaker`, `Headphone` | One output. Some have only a mute switch |
| `PCM` | The volume of played sound, before `Master` |
| `Capture` | The main recording gain |
| `Mic` | On many USB mikes, the recording gain. On other cards, often how much of the mike is played through the speakers |
| `... Boost` | Extra gain for a mike, in a few large steps |

Sound passes through several controls in turn, so any of them can silence it. If you hear nothing,
look for one that is muted or at 0%. PipeWire mutes `Speaker` or `Headphone` to suit what is plugged
in. Without it, you may need to do that yourself:

```bash
amixer -c PCH sset Headphone unmute
```

`alsamixer -c PCH` shows all of the card's controls as sliders. **F3** shows the playback controls,
**F4** the capture controls, and the left and right arrows choose one.

## 6. Playback: set the speaker volume

Start the node with `device` set to the card:

```bash
ros2 run alsa_gain alsa_gain --ros-args -p device:=hw:CARD=PCH -p control:=Master
```

In other terminals, watch the volume, and set it:

```bash
ros2 topic echo /alsa_gain
```

```bash
ros2 topic pub --once /alsa_gain_set alsa_gain_msgs/msg/AlsaGain \
  "{control: Master, device: 'hw:CARD=PCH', percent: [45], muted: false}"
```

```
control: Master
device: hw:CARD=PCH
percent:
- 45
muted: false
---
```

Two things differ from the first tutorial:

- **`device` in a request must be `hw:CARD=PCH`**, exactly as you gave it to the node.
- **The number of channels is the card's.** This card's `Master` has one volume for both speakers, so
  `percent` has one value.

A card also has a limited number of volume steps, so the volume can differ a little from what you
asked for. On this card, 50% becomes 51%.

## 7. Capture: set the mike gain

Start a second node for the mike, in its own namespace. If your mike is another card, use that card's
name, and its control, such as `Mic`:

```bash
ros2 run alsa_gain alsa_gain --ros-args -r __ns:=/mic \
  -p device:=hw:CARD=PCH -p control:=Capture
```

Watch the level in another terminal:

```bash
ros2 run alsa_gain level_meter
```

This records from `default`. For another card, add `-D plughw:CARD=<name>`.

Then set the gain:

```bash
ros2 topic pub --once /mic/alsa_gain_set alsa_gain_msgs/msg/AlsaGain \
  "{control: Capture, device: 'hw:CARD=PCH', percent: [60], muted: false}"
```

As in the first tutorial, aim for an RMS level of around -18 to -12 dBFS for the sound that you are
interested in, without clipping.

If the card has a boost control for your mike, it adds to the `Capture` gain. Set it first, then
adjust `Capture`. If the sound clips even at a low `Capture` gain, lower the boost. If it is too quiet
at 100%, raise it. This sets a boost to step 1 of the card's 0 to 3:

```bash
amixer -c PCH sset 'Internal Mic Boost' 1
```

## 8. Keep the settings after a restart

A sound card does not remember its settings when the power is off. ALSA saves them to a file at a
normal shutdown, and restores them at the next start. A robot often just loses power, so save them
yourself once they are right:

```bash
sudo alsactl store
```

## If something goes wrong

| Symptom | Likely cause |
|---|---|
| `Host is down` | A program uses `default`, which still leads to PipeWire. Create `/etc/asound.conf` (section 4). |
| `Device or resource busy` | Another program has the card open. `fuser -v /dev/snd/*` shows your programs, and with `sudo`, everyone's. |
| No cards are listed, or `Permission denied` | Your user is not in the `audio` group (section 3). |
| The sound plays without an error, but you hear nothing | A control is muted or at 0% (section 5), or `default` is another card. |
| A request has no effect, and the node logs nothing | `device` or `control` in the request doesn't match the node's. |
| PipeWire runs again | A unit was left out of the `mask` command. |

## Learn more

- [alsa_gain_node](../Nodes/alsa_gain_node.md): the node's parameters, and cards that have several
  controls of the same name
- audio2's [Linux audio](https://github.com/rkent/audio2/blob/main/audio2/doc/linux_audio.md) guide:
  ALSA configurations for robots, such as sharing a card between programs, and adding a gain control
  to a mike that has none
