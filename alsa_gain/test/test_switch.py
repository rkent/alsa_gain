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

"""Tests of how the node reads and sets a control's mute or capture switch, without hardware."""

from alsa_gain.mixer_thread import MixerThread, switch_kind
import pytest


class FakeMixer:
    """A mixer control with a playback or a capture switch, recording the calls made."""

    def __init__(self, mute=None, rec=None):
        self.mute = mute
        self.rec = rec
        self.calls = []

    def getvolume(self):  # no units: pyalsaaudio 0.8 (Humble) takes none
        return [50, 50]

    def getmute(self):
        return self.mute

    def getrec(self):
        return self.rec

    def setmute(self, value, *channel):
        self.calls.append(('setmute', value, *channel))

    def setrec(self, value, *channel):
        self.calls.append(('setrec', value, *channel))


class Log:
    """A logger that keeps what it is given."""

    def __init__(self):
        self.lines = []

    def __getattr__(self, level):
        return lambda message: self.lines.append((level, message))


def thread_with(mixer, switch):
    thread = MixerThread('Capture', 'default', log=Log())
    thread.mixer = mixer
    thread.switch = switch
    return thread


@pytest.mark.parametrize('caps, kind', [
    (['Playback Mute', 'Joined Playback Mute'], 'playback'),
    (['Mute'], 'playback'),
    (['Capture Mute', 'Joined Capture Mute'], 'capture'),
    (['Capture Exclusive'], 'capture'),
    (['Playback Mute', 'Capture Mute'], 'playback'),
    ([], None),
])
def test_switch_kind(caps, kind):
    assert switch_kind(caps) == kind


@pytest.mark.parametrize('rec, muted', [
    ([1, 1], False),
    ([0, 0], True),
    ([1, 0], False),  # still recording on one channel
])
def test_capture_switch_read_as_muted(rec, muted):
    thread = thread_with(FakeMixer(rec=rec), 'capture')
    thread.update_mixer()
    assert thread.muted is muted


@pytest.mark.parametrize('mute, muted', [([0, 0], False), ([1, 1], True), ([1, 0], False)])
def test_playback_switch_read_as_muted(mute, muted):
    thread = thread_with(FakeMixer(mute=mute), 'playback')
    thread.update_mixer()
    assert thread.muted is muted


def test_no_switch_is_unmuted_with_a_warning():
    thread = thread_with(FakeMixer(), None)
    thread.update_mixer()
    assert thread.muted is False
    assert any(level == 'warning' for level, _ in thread.log.lines)


def test_muting_a_capture_switch_turns_recording_off():
    mixer = FakeMixer(rec=[1, 1])
    thread = thread_with(mixer, 'capture')
    thread.set_alsa_mute(True)
    thread.set_alsa_mute(False, 1)
    assert mixer.calls == [('setrec', 0), ('setrec', 1, 1)]


def test_muting_a_playback_switch():
    mixer = FakeMixer(mute=[0, 0])
    thread = thread_with(mixer, 'playback')
    thread.set_alsa_mute(True)
    assert mixer.calls == [('setmute', 1)]
