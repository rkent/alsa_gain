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

"""Tests of list_controls' descriptions of mixer controls, without sound hardware."""

from alsa_gain.list_controls import control_labels, control_state, per_channel
import alsaaudio as aa


class FakeMixer:
    """A mixer control with fixed capabilities and values, as alsaaudio.Mixer gives them."""

    def __init__(self, volume_caps=(), switch_caps=(), playback=(), capture=(), mute=(),
                 rec=(), enum=()):
        self.volume_caps = list(volume_caps)
        self.switch_caps = list(switch_caps)
        self.volumes = {aa.PCM_PLAYBACK: list(playback), aa.PCM_CAPTURE: list(capture)}
        self.mute = list(mute)
        self.rec = list(rec)
        self.enum = enum

    def volumecap(self):
        return self.volume_caps

    def switchcap(self):
        return self.switch_caps

    def getvolume(self, pcmtype=aa.PCM_PLAYBACK):
        return self.volumes[pcmtype]

    def getmute(self):
        return self.mute

    def getrec(self):
        return self.rec

    def getenum(self):
        return self.enum


def test_per_channel():
    assert per_channel([75, 75]) == '75'
    assert per_channel([75, 70]) == '75 70'
    assert per_channel([]) == '?'


def test_playback_control():
    # A laptop's Master: one volume for both channels, and a mute switch
    mixer = FakeMixer(['Playback Volume', 'Joined Playback Volume'],
                      ['Playback Mute', 'Joined Playback Mute'], playback=[40, 40], mute=[0, 0])
    assert control_state(mixer) == 'playback 40%, unmuted'


def test_channels_differ():
    mixer = FakeMixer(['Playback Volume'], ['Playback Mute'], playback=[40, 60], mute=[0, 1])
    assert control_state(mixer) == 'playback 40% 60%, unmuted muted'


def test_capture_control():
    # A USB mike's Mic control
    mixer = FakeMixer(['Capture Volume', 'Joined Capture Volume'],
                      ['Capture Mute', 'Joined Capture Mute'], capture=[100], rec=[1])
    assert control_state(mixer) == 'capture 100%, capture on'


def test_common_volume():
    # A boost control whose volume is not playback or capture
    assert control_state(FakeMixer(['Volume'], playback=[0])) == 'volume 0%'


def test_switch_only():
    # IEC958 (S/PDIF): only a switch
    mixer = FakeMixer(switch_caps=['Playback Mute', 'Joined Playback Mute'], mute=[1])
    assert control_state(mixer) == 'muted'


def test_enumerated():
    mixer = FakeMixer(enum=('Headset Mic', ['Headset Mic', 'Headphone Mic']))
    assert control_state(mixer) == 'Headset Mic (of Headset Mic, Headphone Mic)'


def test_nothing():
    assert control_state(FakeMixer()) == 'no volume or switch'


def test_refused_read():
    class Refusing(FakeMixer):

        def getvolume(self, pcmtype=aa.PCM_PLAYBACK):
            raise aa.ALSAAudioError('refused')

    assert control_state(Refusing(['Playback Volume'])) == 'playback ?'


def test_labels_of_repeated_names():
    controls = ['Master', 'IEC958', 'IEC958', 'Input Source']
    assert control_labels(controls) == [
        ('Master', 0, "'Master'"), ('IEC958', 0, "'IEC958',0"), ('IEC958', 1, "'IEC958',1"),
        ('Input Source', 0, "'Input Source'")]
