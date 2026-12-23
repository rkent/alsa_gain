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

"""Tests of the running MixerThread: missed changes, quick requests, and a failing mixer."""

import threading
import time

from alsa_gain import mixer_thread
from alsa_gain.mixer_thread import MixerThread
import pytest


class FakeCard:
    """A stereo control; watched is the mixer that MixerThread opened first."""

    def __init__(self):
        self.volume = [40, 40]
        self.watched = None
        self.opened = 0
        self.closed = 0
        self.unplugged = False


class FakeMixer:
    """
    A mixer with its own copy of the volume, as ALSA's has.

    Its events update only the first channel of the copy, as with PipeWire after amixer. As in
    ALSA, setting a channel to the volume in the copy does not reach the card.
    """

    def __init__(self, card, read_fd):
        self.card = card
        self.read_fd = read_fd
        self.copy = list(card.volume)
        card.opened += 1
        if card.watched is None:
            card.watched = self

    def switchcap(self):
        return ['Playback Mute']

    def polldescriptors(self):
        return [(self.read_fd, 1)]

    def handleevents(self):
        mixer_thread.os.read(self.read_fd, 100)
        if self.card.unplugged:
            raise mixer_thread.aa.ALSAAudioError('No such device')
        self.copy[0] = self.card.volume[0]

    def getvolume(self):  # no units: pyalsaaudio 0.8 (Humble) takes none
        return list(self.copy)

    def setvolume(self, volume, channel=None, /):  # pyalsaaudio 0.8 takes no keywords
        for i in range(2) if channel is None else [channel]:
            if self.copy[i] != volume:
                self.copy[i] = self.card.volume[i] = volume

    def getmute(self):
        return [0, 0]

    def close(self):
        self.card.closed += 1


class Guard:
    """Records the volume at each publication."""

    def __init__(self):
        self.thread = None
        self.published = []

    def trigger(self):
        self.published.append(self.thread.volume)


def wait_for(condition):
    end = time.monotonic() + 5
    while not condition() and time.monotonic() < end:
        time.sleep(0.005)
    assert condition()


@pytest.fixture
def running(monkeypatch):
    """Run a MixerThread on a FakeCard. Gives the card, the thread, its guard and an event."""
    card = FakeCard()
    read_fd, write_fd = mixer_thread.os.pipe()
    monkeypatch.setattr(mixer_thread.aa, 'mixers', lambda **kwargs: ['Master'])
    monkeypatch.setattr(mixer_thread.aa, 'Mixer', lambda **kwargs: FakeMixer(card, read_fd))
    guard = Guard()
    mixer = guard.thread = MixerThread('Master', 'default', guard)
    runner = threading.Thread(target=mixer.run, daemon=True)
    runner.start()
    wait_for(lambda: guard.published)
    yield card, mixer, guard, lambda: mixer_thread.os.write(write_fd, b'x')
    mixer.close()
    runner.join(5)
    assert not runner.is_alive()
    mixer_thread.os.close(read_fd)
    mixer_thread.os.close(write_fd)
    assert card.closed == card.opened - 1  # All but the watched mixer


def test_event_that_misses_a_channel(running):
    card, mixer, guard, event = running
    card.volume = [25, 25]
    event()
    wait_for(lambda: len(guard.published) > 1)
    assert guard.published[1] == [25, 25]
    assert card.watched.getvolume() == [25, 40]  # The mixer itself is stale


def test_second_channel_changes_after_the_event(running):
    card, mixer, guard, event = running
    card.volume = [25, 40]
    event()
    wait_for(lambda: mixer.volume == [25, 40])
    card.volume = [25, 25]  # without an event
    wait_for(lambda: mixer.volume == [25, 25])
    assert guard.published == [[40, 40], [25, 40], [25, 25]]


def test_refresh_finds_a_change_without_an_event(running):
    card, mixer, guard, _ = running
    card.volume = [30, 30]
    mixer.refresh()
    wait_for(lambda: guard.published[-1] == [30, 30])


def test_refresh_publishes_an_unchanged_volume(running):
    _, mixer, guard, _ = running
    mixer.refresh()
    wait_for(lambda: len(guard.published) == 2)
    assert guard.published == [[40, 40], [40, 40]]


def test_set_a_volume_that_the_stale_mixer_already_has(running):
    card, mixer, guard, _ = running
    card.volume = [30, 30]
    mixer.volume = [40]
    wait_for(lambda: len(guard.published) == 2)
    assert card.volume == [40, 40]
    assert guard.published[-1] == [40, 40]


def test_set_a_volume_per_channel(running):
    card, mixer, guard, _ = running
    mixer.volume = [20, 35]
    wait_for(lambda: len(guard.published) == 2)
    assert card.volume == [20, 35]
    assert guard.published[-1] == [20, 35]


def test_quick_requests_are_all_handled(running):
    card, mixer, guard, _ = running
    # The second asks for the volume stored before the first is handled
    mixer.request([20], False)
    mixer.request([40], False)
    mixer.request([], False)
    wait_for(lambda: len(guard.published) == 2)
    assert card.volume == [40, 40]
    mixer.request([20], False)
    wait_for(lambda: card.volume == [20, 20])


def test_request_after_a_set_that_new_mixers_do_not_have_yet(running, monkeypatch):
    card, mixer, guard, _ = running
    open_mixer = mixer.open_mixer
    set_at = []

    def late_mixer():  # For a while after a change, a new mixer has the old volume
        fresh = open_mixer()
        if set_at and time.monotonic() - set_at[0] < mixer_thread.SETTLE_TIME / 2:
            fresh.copy = [40, 40]
        return fresh

    monkeypatch.setattr(mixer, 'open_mixer', late_mixer)
    mixer.request([20], False)
    wait_for(lambda: card.volume == [20, 20])
    set_at.append(time.monotonic())
    mixer.request([40], False)
    wait_for(lambda: card.volume == [40, 40])


def test_request_that_changes_nothing_is_not_published(running):
    card, mixer, guard, _ = running
    mixer.request([40], False)
    mixer.request([101], False)  # ignored, as it is out of range
    mixer.request([1, 2, 3], False)
    wait_for(mixer.commands.empty)
    mixer.request([50], False)
    wait_for(lambda: card.volume == [50, 50])
    wait_for(lambda: len(guard.published) > 1)
    assert guard.published == [[40, 40], [50, 50]]


def test_burst_of_commands(running):
    # More than one read of the pipe can take, even at a byte each
    card, mixer, _, _ = running
    for i in range(3000):
        mixer.volume = [i % 100]
    mixer.volume = [73, 74]
    wait_for(lambda: card.volume == [73, 74])
    assert mixer.ready


def test_commands_do_not_block_when_the_thread_is_not_reading():
    mixer = MixerThread('Master', 'default')  # not run
    for _ in range(70000):  # more than a pipe holds
        mixer.refresh()
    mixer.close()
    mixer_thread.os.close(mixer.read_fd)


def test_unplugged_card_is_a_failure(running):
    card, mixer, guard, event = running
    assert mixer.ready and not mixer.failed
    card.unplugged = True
    event()
    wait_for(lambda: len(guard.published) == 2)  # The guard tells the owner
    assert mixer.failed
    assert not mixer.ready
    mixer.refresh()  # The thread has ended: neither an error nor a wait
