# Copyright 2026 R. Kent James <kent@caspia.com>
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
List the ALSA mixer devices and their mixer controls, with each control's state.

For default and each card's hw:CARD=<id> (or the devices given with -D), it lists the
device's controls with their volume (percent, per channel when the channels differ), their
switch (playback muted or unmuted, capture on or off), and an enumerated control's value, and
marks the control that alsa_gain_node chooses with control:=auto.

Control names are quoted as amixer writes them, since many have spaces ('Input Source'). A
device has several controls of one name when they have different indexes; those are listed
with the index, such as 'IEC958',0 and 'IEC958',1. Either form can be given to amixer sget.
It only reads the controls: it changes nothing.
"""

import argparse
import sys

from alsa_gain.mixer_thread import (alsa_volume_caps, CAPTURE_SWITCH, choose_control,
                                    PLAYBACK_SWITCH)
import alsaaudio as aa

# Volume capabilities as alsaaudio.Mixer.volumecap() names them
COMMON_VOLUME = ('Volume', 'Joined Volume')
PLAYBACK_VOLUME = ('Playback Volume', 'Joined Playback Volume')
CAPTURE_VOLUME = ('Capture Volume', 'Joined Capture Volume')


def per_channel(values: list, word=str) -> str:
    """Write a value per channel, once when every channel has the same value."""
    words = [word(value) for value in values]
    if not words:
        return '?'
    return words[0] if len(set(words)) == 1 else ' '.join(words)


def read(get, word=str) -> str:
    """Read a value from the mixer, written per channel; '?' if ALSA refuses."""
    try:
        return per_channel(get(), word)
    except aa.ALSAAudioError:
        return '?'


def control_state(mixer) -> str:
    """Describe a mixer control's volume, switch and enumerated value, from ALSA."""
    volume_caps = mixer.volumecap()
    switch_caps = mixer.switchcap()
    parts = []
    if any(cap in COMMON_VOLUME for cap in volume_caps):
        parts.append('volume ' + read(mixer.getvolume, lambda v: f'{v}%'))
    elif any(cap in PLAYBACK_VOLUME for cap in volume_caps):
        parts.append('playback ' + read(lambda: mixer.getvolume(aa.PCM_PLAYBACK),
                                        lambda v: f'{v}%'))
    if any(cap in CAPTURE_VOLUME for cap in volume_caps):
        parts.append('capture ' + read(lambda: mixer.getvolume(aa.PCM_CAPTURE),
                                       lambda v: f'{v}%'))
    if any(cap in PLAYBACK_SWITCH for cap in switch_caps):
        parts.append(read(mixer.getmute, lambda v: 'muted' if v else 'unmuted'))
    if any(cap in CAPTURE_SWITCH for cap in switch_caps):
        parts.append('capture ' + read(mixer.getrec, lambda v: 'on' if v else 'off'))
    try:
        enum = mixer.getenum()
    except aa.ALSAAudioError:
        enum = ()
    if enum:
        value, choices = enum
        parts.append(f'{value} (of {", ".join(choices)})')
    return ', '.join(parts) or 'no volume or switch'


def control_labels(controls: list[str]) -> list[tuple[str, int, str]]:
    """
    Give each control its index among the controls of its name, and a label.

    The label is the name quoted as amixer writes it, 'name', with its index, 'name',index,
    when the device has several of that name.
    """
    counts = {name: controls.count(name) for name in controls}
    seen = {}
    labels = []
    for name in controls:
        index = seen.get(name, 0)
        seen[name] = index + 1
        label = f"'{name}',{index}" if counts[name] > 1 else f"'{name}'"
        labels.append((name, index, label))
    return labels


def all_devices() -> list[tuple[str, str]]:
    """Return default and each card's hw:CARD=<id>, each with a description."""
    devices = [('default', '')]
    for index, card in zip(aa.card_indexes(), aa.cards()):
        try:
            name = aa.card_name(index)[0]
        except aa.ALSAAudioError:
            name = ''
        devices.append((f'hw:CARD={card}', name))
    return devices


def list_device(device: str, description: str) -> bool:
    """Print a device's controls and their state; return False if it cannot be opened."""
    print(f'{device}  ({description})' if description else device)
    try:
        controls = aa.mixers(device=device)
    except aa.ALSAAudioError as error:
        print(f'  cannot open its mixer: {error}')
        return False
    if not controls:
        print('  no mixer controls')
        return True
    chosen = choose_control(list(dict.fromkeys(controls)), alsa_volume_caps(device))
    labels = control_labels(controls)
    width = max(len(label) for _, _, label in labels)
    for name, index, label in labels:
        try:
            mixer = aa.Mixer(control=name, id=index, device=device)
        except aa.ALSAAudioError as error:
            state = f'cannot open: {error}'
        else:
            try:
                state = control_state(mixer)
            finally:
                mixer.close()
        mark = '  <- auto' if name == chosen and index == 0 else ''
        print(f'  {label:<{width}}  {state}{mark}')
    return True


def main(args=None) -> None:
    """List the mixer devices' controls."""
    parser = argparse.ArgumentParser(
        description='List the ALSA mixer devices and their mixer controls, with each '
                    "control's volume and switches. '<- auto' marks the control "
                    'alsa_gain_node chooses with control:=auto.')
    parser.add_argument('-D', '--device', action='append',
                        help='mixer device to list, such as default or hw:CARD=PCH; may be '
                             'given more than once (default: default and every card)')
    opts = parser.parse_args(args)

    devices = [(device, '') for device in opts.device] if opts.device else all_devices()
    ok = True
    for number, (device, description) in enumerate(devices):
        if number:
            print()
        ok = list_device(device, description) and ok
    if opts.device and not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
