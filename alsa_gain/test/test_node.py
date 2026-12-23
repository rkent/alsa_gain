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

"""Tests of alsa_gain_node with a fake ALSA."""

import os
import threading
import time

from alsa_gain import alsa_gain, mixer_thread
from alsa_gain_msgs.msg import AlsaGain, AlsaMute
import pytest
import rclpy
from rclpy.qos import DurabilityPolicy, QoSProfile


class FakeMixer:
    """A stereo control, whose state is the class's as all mixers share the card."""

    volume = [40, 40]
    mute = [0, 0]
    unplugged = False
    fd = None

    def volumecap(self):
        return ['Playback Volume']

    def switchcap(self):
        return ['Playback Mute']

    def polldescriptors(self):
        return [(self.fd, 1)]

    def handleevents(self):
        os.read(self.fd, 100)
        if self.unplugged:
            raise mixer_thread.aa.ALSAAudioError('No such device')

    def getvolume(self):
        return list(self.volume)

    def setvolume(self, volume, channel=None, /):
        for i in range(2) if channel is None else [channel]:
            self.volume[i] = volume

    def getmute(self):
        return list(self.mute)

    def setmute(self, value, channel=None, /):
        for i in range(2) if channel is None else [channel]:
            self.mute[i] = value

    def close(self):
        pass


@pytest.fixture
def card(monkeypatch):
    """Give the fake card's class, and a function that sends an event from it."""
    read_fd, write_fd = os.pipe()
    monkeypatch.setattr(FakeMixer, 'volume', [40, 40])
    monkeypatch.setattr(FakeMixer, 'mute', [0, 0])
    monkeypatch.setattr(FakeMixer, 'unplugged', False)
    monkeypatch.setattr(FakeMixer, 'fd', read_fd)
    monkeypatch.setattr(mixer_thread.aa, 'mixers', lambda **kwargs: ['Master'])
    monkeypatch.setattr(mixer_thread.aa, 'Mixer', lambda **kwargs: FakeMixer())
    yield FakeMixer, lambda: os.write(write_fd, b'x')
    os.close(read_fd)
    os.close(write_fd)


def test_quick_requests_then_unplugged(card, monkeypatch):
    """Requests that undo each other all count, and the node exits when its card goes."""
    fake, event = card
    states = []

    def use_node(node):
        try:
            end = time.monotonic() + 5
            while not node.mixer_thread.ready and time.monotonic() < end:
                time.sleep(0.005)
            for percent, muted in ([20], True), ([40], False), ([30], True), ([40], True):
                node.handle_set_gain(
                    AlsaGain(control='Master', device='default', percent=percent))
                node.handle_set_mute(
                    AlsaMute(control='Master', device='default', muted=muted))
            while (fake.volume, fake.mute) != ([40, 40], [1, 1]) and time.monotonic() < end:
                time.sleep(0.005)
            time.sleep(0.05)
            states.append((list(fake.volume), list(fake.mute)))
        finally:
            fake.unplugged = True
            event()

    class Node(alsa_gain.AlsaGainNode):

        def __init__(self):
            super().__init__()
            threading.Thread(target=use_node, args=[self], daemon=True).start()

    monkeypatch.setattr(alsa_gain, 'AlsaGainNode', Node)
    assert alsa_gain.main([]) == 1
    assert states == [([40, 40], [1, 1])]


@pytest.mark.parametrize('value, seconds', [('2', 2.0), ('0.5', 0.5)])
def test_publish_period_integer_or_double(card, value, seconds):
    rclpy.init(args=['--ros-args', '-p', f'publish_period:={value}'])
    try:
        node = alsa_gain.AlsaGainNode()
        try:
            assert node.timer.timer_period_ns == seconds * 1e9
        finally:
            node.mixer_thread.close()
            node.thread.join(5)
            node.destroy_node()
    finally:
        rclpy.try_shutdown()


@pytest.mark.parametrize('value', ['0', '-1.0', 'fast', 'true'])
def test_invalid_publish_period_exits(card, value):
    assert alsa_gain.main(['--ros-args', '-p', f'publish_period:={value}']) == 1


def test_gain_and_mute_are_set_and_published_separately(card):
    fake, _ = card
    rclpy.init(args=[])
    node = alsa_gain.AlsaGainNode()
    gains = []
    mutes = []
    node.create_subscription(AlsaGain, 'alsa_gain', gains.append, 10)
    node.create_subscription(AlsaMute, 'alsa_mute', mutes.append, 10)
    set_gain = node.create_publisher(AlsaGain, 'alsa_gain_set', 10)
    set_mute = node.create_publisher(AlsaMute, 'alsa_mute_set', 10)

    def spin_until(volume, muted):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=0.05)
            if (gains and mutes and list(gains[-1].percent) == volume
                    and mutes[-1].muted is muted):
                return
        raise AssertionError(f'{gains} {mutes}, not {volume} {muted}')

    ours = {'control': 'Master', 'device': 'default'}
    try:
        end = time.monotonic() + 10
        while not (node.mixer_thread.ready and set_gain.get_subscription_count()
                   and set_mute.get_subscription_count()) and time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=0.05)
        set_mute.publish(AlsaMute(muted=True, **ours))
        spin_until([40, 40], True)
        set_gain.publish(AlsaGain(percent=[25], **ours))
        spin_until([25, 25], True)  # still muted
        set_gain.publish(AlsaGain(**ours))  # no percent: ignored
        set_mute.publish(AlsaMute(muted=False, control='Master', device='other'))
        set_mute.publish(AlsaMute(muted=False, control='Speaker', device='default'))
        set_gain.publish(AlsaGain(percent=[30], **ours))
        spin_until([30, 30], True)
        set_mute.publish(AlsaMute(muted=False, **ours))
        spin_until([30, 30], False)
        assert (fake.volume, fake.mute) == ([30, 30], [0, 0])
        assert (gains[-1].control, gains[-1].device) == ('Master', 'default')
        assert (mutes[-1].control, mutes[-1].device) == ('Master', 'default')
    finally:
        node.mixer_thread.close()
        node.thread.join(5)
        node.destroy_node()
        rclpy.try_shutdown()


@pytest.fixture
def ready_node(card):
    """Give a node whose mixer is ready, and that publishes only the changes in a test."""
    rclpy.init(args=['--ros-args', '-p', 'publish_period:=1000'])
    node = alsa_gain.AlsaGainNode()
    end = time.monotonic() + 10
    while not node.mixer_thread.ready and time.monotonic() < end:
        time.sleep(0.005)
    yield node
    node.mixer_thread.close()
    node.thread.join(5)
    node.destroy_node()
    rclpy.try_shutdown()


def test_late_subscriber_gets_the_present_state(ready_node):
    node = ready_node
    node.publish_state()
    node.mixer_thread.request([25], True)
    end = time.monotonic() + 10
    while node.mixer_thread.volume != [25, 25] and time.monotonic() < end:
        time.sleep(0.005)
    for _ in range(10):
        rclpy.spin_once(node, timeout_sec=0.05)  # publish the change

    states = []
    latched = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    node.create_subscription(AlsaGain, 'alsa_gain', states.append, latched)
    node.create_subscription(AlsaMute, 'alsa_mute', states.append, latched)
    while len(states) < 2 and time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
    # Only the last message of each, and not the state before it
    ours = {'control': 'Master', 'device': 'default'}
    assert sorted(states, key=repr) == [
        AlsaGain(percent=[25, 25], **ours), AlsaMute(muted=True, **ours)]


@pytest.mark.parametrize('control, device', [('Speaker', 'default'), ('Master', '')])
def test_unmatched_request_is_logged(ready_node, capfd, control, device):
    ready_node.handle_set_gain(AlsaGain(control='Master', device='default', percent=[40]))
    assert 'Ignoring' not in ''.join(capfd.readouterr())
    for _ in range(3):
        ready_node.handle_set_mute(AlsaMute(control=control, device=device, muted=True))
    log = ''.join(capfd.readouterr())
    assert log.count(
        f"Ignoring a request for control '{control}' on device '{device}': this node has "
        "control 'Master' on device 'default'") == 1  # throttled
    assert not ready_node.mixer_thread.muted
