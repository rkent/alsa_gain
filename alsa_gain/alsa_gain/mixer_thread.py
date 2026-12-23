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

# Run alsa mixer polling in a separate thread

from contextlib import contextmanager
import logging
import os
import queue
import re
import selectors
import threading
import time

import alsaaudio as aa

# Used when MixerThread is not given a logger, such as the node's
logger = logging.getLogger(__name__)

# Control names that ask for the control to be found automatically
AUTO_CONTROLS = ('auto', '')

# Usual names of a device's main playback volume control, most preferred first
PREFERRED_CONTROLS = ('Master', 'Speaker', 'PCM', 'Headphone')

# Switches, as alsaaudio.Mixer.switchcap() names them: a playback switch mutes, a capture
# switch turns recording on and off
PLAYBACK_SWITCH = ('Mute', 'Joined Mute', 'Playback Mute', 'Joined Playback Mute')
CAPTURE_SWITCH = ('Capture Mute', 'Joined Capture Mute', 'Capture Exclusive')

# Seconds without an event after a change before the control is read once more
SETTLE_TIME = 0.1


def is_auto(control: str) -> bool:
    """Tell whether a control name asks for the control to be found automatically."""
    return control in AUTO_CONTROLS


def parse_control(control: str) -> tuple[str, int]:
    """
    Split a control into the control's name and its index among the controls of that name.

    A device can have several controls of one name, such as Capture,0 and Capture,1: Name,index
    names one, and a name alone is index 0. The name may be in single quotes, as amixer and
    list_controls write it: 'Input Source',1.
    """
    match = re.fullmatch(r"'(.*)'(?:,(\d+))?|(.*?),(\d+)", control.strip())
    if not match:
        return control.strip(), 0
    if match.group(1) is not None:
        return match.group(1), int(match.group(2) or 0)
    return match.group(3), int(match.group(4))


def control_name(name: str, index: int) -> str:
    """Write a control as the node publishes it: its name, with ,index unless that is 0."""
    return name if index == 0 else f'{name},{index}'


def means_control(requested: str, configured: str, control: str) -> bool:
    """
    Tell whether a request's control means the node's control.

    configured is the control the node was given, control the one it opened (as
    control_name writes it). A request may name the control in any form parse_control
    takes, so Capture, Capture,0 and 'Capture',0 are one control; with configured 'auto'
    (or empty), it may also name 'auto' or leave it empty.
    """
    if is_auto(requested):
        return is_auto(configured)
    return parse_control(requested) == parse_control(control)


def switch_kind(switch_caps: list[str]) -> str | None:
    """
    Tell which switch the node reports and sets as muted: 'playback', 'capture' or None.

    switch_caps is the control's switchcap(). A playback switch is a mute switch; a capture
    switch is muted when it is off, as amixer's [off] for a capture control means. A control
    with both is taken as a playback control.
    """
    if any(cap in PLAYBACK_SWITCH for cap in switch_caps):
        return 'playback'
    if any(cap in CAPTURE_SWITCH for cap in switch_caps):
        return 'capture'
    return None


def choose_control(controls: list[str], volume_caps) -> str | None:
    """
    Choose the main volume control from a device's controls.

    The first control in PREFERRED_CONTROLS that the device has with a volume wins: some
    have only a mute switch. Otherwise, the first control with a playback volume, then
    Capture, then the first with a capture volume, then the first with any volume, such as a
    mike boost, in the device's order.

    volume_caps(name) returns the control's volume capabilities, as
    alsaaudio.Mixer.volumecap() does (e.g. ['Playback Volume', 'Joined Playback Volume']).
    Return None if no control has a volume.
    """
    caps = {name: volume_caps(name) for name in controls}
    for name in PREFERRED_CONTROLS:
        if any(cap in ('Volume', 'Playback Volume') for cap in caps.get(name, [])):
            return name
    for name in controls:
        if 'Playback Volume' in caps[name]:
            return name
    if 'Capture Volume' in caps.get('Capture', []):
        return 'Capture'
    for name in controls:
        if 'Capture Volume' in caps[name]:
            return name
    for name in controls:
        if caps[name]:
            return name
    return None


def volume_to_set(current: list[int], requested) -> list[int] | None:
    """
    Choose the volume to set for a request, or None if the request changes nothing.

    current is the control's volume, a percentage per channel. requested is the request's:
    empty to leave the volume alone, one value for every channel, or a value per channel.
    Raise ValueError for any other number of values, or a value outside 0 to 100.
    """
    requested = [int(value) for value in requested]
    if not requested:
        return None
    if any(value < 0 or value > 100 for value in requested):
        raise ValueError(f'volume {requested} is not between 0 and 100 percent')
    if len(requested) == 1:
        return None if all(value == requested[0] for value in current) else requested
    if len(requested) != len(current):
        raise ValueError(
            f'volume {requested} has {len(requested)} values, but the control has '
            f'{len(current)} channels')
    return None if requested == current else requested


def alsa_volume_caps(device: str):
    """Return a volume_caps function for choose_control that asks ALSA about the device."""
    def volume_caps(name: str) -> list[str]:
        try:
            return aa.Mixer(control=name, device=device).volumecap()
        except aa.ALSAAudioError:
            return []
    return volume_caps


def mixer_devices() -> list:
    """
    Return the names of the ALSA devices that have mixer controls, to suggest for device.

    These are default and each card's hw:CARD=<id>. A device defined in an ALSA configuration
    file (a ctl. entry) also works, but cannot be listed.
    """
    devices = []
    for name in ['default'] + [f'hw:CARD={card}' for card in aa.cards()]:
        try:
            if aa.mixers(device=name):
                devices.append(name)
        except aa.ALSAAudioError:
            pass
    return devices


class MixerThread:

    def __init__(self, control, device, publish_guard=None, log=None):
        """
        Watch and set an ALSA mixer control in a thread.

        control is the control's name, Name,index for one of several controls of that name
        (see parse_control), or 'auto' (or empty) to choose the device's main volume control
        with choose_control once the thread runs; the control property then gives the name
        chosen.

        log is the logger to use, such as a ROS node's; Python's logging module if it is None.
        Messages are formatted before they are logged, as a ROS logger requires.
        """
        self.log = log if log is not None else logger
        self.mixer = None
        self.sel = selectors.DefaultSelector()
        self.lock = threading.Lock()
        self._volume = None
        self._muted = None
        self.publish_guard = publish_guard
        self._control = control if is_auto(control) else control_name(*parse_control(control))
        self.device = device
        self.commands = queue.SimpleQueue()  # from send to the thread
        self.read_fd, self.write_fd = os.pipe()  # wakes the thread for a command
        os.set_blocking(self.write_fd, False)
        self.shutdown_event = threading.Event()
        self.mute_warned = False
        self.switch = None  # switch_kind() of the control, once it is open
        self._failed = False
        self.open_mixer = None  # opens another mixer of the control, once it is open
        self.settling = False  # whether to read the control again after SETTLE_TIME
        self.set_time = -SETTLE_TIME  # time.monotonic() when the control was last set

    @property
    def control(self) -> str:
        """
        Name of the control, as control_name writes it: Name, or Name,index for an index > 0.

        With control 'auto', the one chosen once the choice is made. Thread-safe.
        """
        with self.lock:
            return self._control

    @property
    def ready(self) -> bool:
        """Tell whether the mixer is open and its volume and mute state read. Thread-safe."""
        with self.lock:
            return (self.mixer is not None and self._volume is not None
                    and not self._failed)

    @property
    def failed(self) -> bool:
        """Tell whether the mixer could not be opened, or failed later. Thread-safe."""
        with self.lock:
            return self._failed

    @property
    def volume(self) -> list[int]:
        """Get current volume percentage in a thread-safe manner."""
        with self.lock:
            return self._volume

    @volume.setter
    def volume(self, value):
        """
        Thread-safe setter for volume, typically used on main thread.

        value can be an int, which sets all channels to that volume,
        or a list of ints for per-channel volume.
        """
        if self.mixer and value is not None:
            self.send({'command': 'set_volume', 'volume': value})
        else:
            self.log.warning('Mixer object is not initialized; cannot set volume.')

    @property
    def muted(self) -> bool:
        """Thread-safe getter for mute state."""
        with self.lock:
            return self._muted

    @muted.setter
    def muted(self, value):
        """
        Thread-safe setter for mute, typically used on main thread.

        value can be a bool, which sets all channels to that mute state,
        or a list of bools for per-channel mute.
        """
        self.log.debug(f'Setting muted to {value} in setter')

        if self.mixer:
            self.send({'command': 'set_mute', 'mute': value})
            self.log.debug(f'Property set: muted -> {value}')
        else:
            self.log.warning('Mixer object is not initialized; cannot set mute.')

    def refresh(self) -> None:
        """Ask the thread to read the control again and trigger publish_guard. Thread-safe."""
        self.send({'command': 'refresh'})

    def request(self, volume: list[int] | None = None, muted: bool | None = None) -> None:
        """
        Ask the thread to set the volume or mute state, where they differ. Thread-safe.

        volume is as volume_to_set takes it. None leaves the volume or mute state alone. The
        thread compares the request with the control's state once it has handled the requests
        before it: the volume and muted properties do not have those yet. It logs and ignores a
        request that is not valid.
        """
        self.send({'command': 'request', 'volume': volume, 'mute': muted})

    @contextmanager
    def fresh_mixer(self):
        """
        Open the control again, to read or set its present state.

        An open mixer keeps its own copy of the state, updated by events. With PipeWire's ALSA
        plugin an event can be missing: after amixer sets both channels, the copy keeps the old
        volume of the second. Reads then report it, and setting that volume does nothing. A
        newly opened mixer has the present state. If it cannot be opened, this gives the mixer
        that is watched for events, or None when closing.
        """
        mixer = fresh = self.mixer
        if mixer and self.open_mixer:
            try:
                fresh = self.open_mixer()
            except aa.ALSAAudioError as error:
                self.log.debug(f'Cannot open the mixer again: {error}')
        try:
            yield fresh
        finally:
            if fresh is not mixer:
                fresh.close()

    def update_mixer(self, mixer_obj=None, only_changes: bool = False) -> None:
        """
        Read the control's state, store it in thread-safe properties and trigger publish_guard.

        mixer_obj is the mixer to read, by default a newly opened one. With only_changes,
        publish_guard is triggered only if the state differs from the one stored.
        """
        if mixer_obj is None:
            with self.fresh_mixer() as fresh:
                if fresh:
                    self.update_mixer(fresh, only_changes)
                else:
                    self.log.debug('No mixer to read.')
        else:
            volume = mixer_obj.getvolume()  # Percentages, in every pyalsaaudio version
            muted = self.read_muted(mixer_obj)
            with self.lock:
                changed = (volume, muted) != (self._volume, self._muted)
                self._volume = volume
                self._muted = muted
            if only_changes and not changed:
                return

            self.log.debug(f'Mixer event: volume {volume}%, muted {muted}')
            if self.publish_guard:
                self.publish_guard.trigger()

    def read_muted(self, mixer_obj) -> bool:
        """Read whether the control is muted, by its playback or capture switch."""
        try:
            if self.switch == 'capture':
                # Muted when recording is off on every channel
                return not any(mixer_obj.getrec())
            if self.switch == 'playback':
                return all(mixer_obj.getmute())
            raise aa.ALSAAudioError('no switch')
        except aa.ALSAAudioError:
            if not self.mute_warned:
                self.log.warning(
                    'The control has no mute or capture switch; '
                    'assuming unmuted.'
                )
                self.mute_warned = True
            return False  # Assume not muted if unsupported

    def register_mixer(self, control: str, device: str) -> bool:
        """
        Open the ALSA mixer control and watch it for changes.

        Use the appropriate control name for your system (e.g., 'Master', 'PCM', or
        'Capture,1' for the second control named Capture). Return whether the mixer was
        opened; if not, the reason has been logged.
        """
        if self.mixer is not None:
            self.log.warning('Mixer is already being monitored.')
            return True
        # The device is a mixer (control) device, such as default or hw:CARD=PCH: not a PCM
        # device, whose names (such as hw:CARD=PCH,DEV=0) a mixer cannot open
        try:
            avail_controls = aa.mixers(device=device)
        except aa.ALSAAudioError as error:
            self.log.warning(f"Cannot open the mixer of device '{device}': {error}")
            self.log.info(f'Mixer devices: {", ".join(mixer_devices())}')
            return False
        if not avail_controls:
            self.log.warning(f"Device '{device}' has no mixer controls")
            self.log.info(f'Mixer devices: {", ".join(mixer_devices())}')
            return False
        if is_auto(control):
            chosen = choose_control(avail_controls, alsa_volume_caps(device))
            if chosen is None:
                self.log.warning(
                    f"No control with a volume on device '{device}'. "
                    f'Its controls: {avail_controls}'
                )
                return False
            self.log.info(
                f"Chose control '{chosen}' on device '{device}' "
                f'from {avail_controls}'
            )
            name, index = chosen, 0
            with self.lock:
                self._control = chosen
        else:
            name, index = parse_control(control)
        if name not in avail_controls:
            self.log.warning(
                f"Invalid control '{control}' for device '{device}'."
            )
            try:
                avail_controls = aa.mixers(device=device)
                self.log.info(
                    f"Available mixer controls on device '{device}': "
                    f'{avail_controls}'
                )
            except aa.ALSAAudioError as e2:
                self.log.error(
                    f"Error retrieving available mixers, device '{device}': "
                    f'{e2}'
                )
            return False
        count = avail_controls.count(name)
        if index >= count:
            self.log.warning(
                f"Device '{device}' has {count} control{'s' if count > 1 else ''} named "
                f"'{name}', with index{'es' if count > 1 else ''} 0"
                f"{f' to {count - 1}' if count > 1 else ''}: it has no '{name}',{index}."
            )
            return False

        def open_mixer():
            return aa.Mixer(control=name, id=index, device=device)

        try:
            mixer = open_mixer()
        except aa.ALSAAudioError as e:
            self.log.warning(f'Error opening mixer: {e}')
            try:
                avail_controls = aa.mixers(device=device)
                self.log.info(
                    f"Available mixer controls on device '{device}': "
                    f'{avail_controls}'
                )
            except aa.ALSAAudioError as e2:
                self.log.error(
                    f"Error retrieving available mixers, device '{device}': "
                    f'{e2}'
                )
            return False
        self.switch = switch_kind(mixer.switchcap())
        self.open_mixer = open_mixer

        # Get the pollable file descriptor and event mask
        # polldescriptors() returns a list of tuples: [(fd, event_mask), ...]
        descriptors = mixer.polldescriptors()
        if not descriptors:
            self.log.warning('Could not get poll descriptors for the mixer.')
            mixer.close()
            return False

        # In most cases, there will be only one descriptor
        fd, event_mask = descriptors[0]

        # Register the file descriptor with selector and callback
        # The 'data' field stores the mixer object.
        mixer_data = {'params': None, 'callback': self.handle_mixer_event}
        self.sel.register(fd, selectors.EVENT_READ, data=mixer_data)
        self.log.debug('Registered mixer fd with selector.')
        with self.lock:
            self.mixer = mixer
        self.log.info(
            f"Monitoring '{control_name(name, index)}' control on device '{device}'.")
        return True

    def set_alsa_mute(self, mute: bool, channel: int | None = None, mixer=None) -> None:
        """Set ALSA mute state for channel or all channels, with mixer or the one watched."""
        mixer = mixer or self.mixer
        if mixer:
            self.log.debug(f'Set alsa mute to {mute} channel {channel}')
            try:
                # A capture switch mutes by turning recording off
                if self.switch == 'capture':
                    set_switch, value = mixer.setrec, int(not mute)
                elif self.switch == 'playback':
                    set_switch, value = mixer.setmute, int(bool(mute))
                else:
                    raise aa.ALSAAudioError('no switch')
                if type(channel) is int:
                    set_switch(value, channel)
                else:
                    set_switch(value)
            except aa.ALSAAudioError:
                if not self.mute_warned:
                    self.log.warning(
                        'The control has no mute or capture switch; '
                        'cannot set mute state.'
                    )
                    self.mute_warned = True
        else:
            self.log.warning('Mixer object is not initialized; cannot set mute.')

    def set_alsa_volume(self, volume: int, channel: int | None = None, mixer=None) -> None:
        """Set ALSA volume for channel or all channels, with mixer or the one watched."""
        mixer = mixer or self.mixer
        if mixer:
            self.log.debug(f'Set alsa volume to {volume} channel {channel}')
            try:
                if type(channel) is int:
                    mixer.setvolume(volume, channel)  # pyalsaaudio 0.8 takes no keywords
                else:
                    mixer.setvolume(volume)
            except aa.ALSAAudioError as e:
                self.log.error(f'Error setting alsa volume: {e}')
        else:
            self.log.warning('Mixer object is not initialized; cannot set volume.')

    def handle_mixer_event(self, _) -> None:
        """Handle mixer event callback."""
        # Read the event to clear the ALSA buffer and get new volume/status
        # We don't necessarily need the return values, but the read() call
        # is necessary to process the event within ALSA's C library.
        mixer = self.mixer  # close, on the main thread, may set it to None meanwhile
        if mixer:
            mixer.handleevents()  # Raises ALSAAudioError if the card is gone: see run
            self.update_mixer()
            self.settling = True  # The rest of the change may come without an event
        elif self.shutdown_event.is_set():
            self.log.debug('Mixer event while closing, ignored.')
        else:
            self.log.warning('Mixer object is not initialized in event handler.')

    def send(self, message: dict) -> None:
        """
        Queue a command for the thread and wake it. Thread-safe, and never blocks.

        The pipe only wakes the thread. If it is full, a wake-up is waiting already; if the
        thread has closed its end, the thread has ended and no command can be handled.
        """
        self.commands.put(message)
        try:
            os.write(self.write_fd, b'.')
        except (BlockingIOError, BrokenPipeError):
            pass

    def handle_message_event(self, _) -> None:
        """Handle the commands queued by send, when the pipe wakes the thread."""
        os.read(self.read_fd, 1024)  # Before the queue is read, so no command is missed
        # Just after a change, a newly opened mixer may still have the old state, and setting
        # that state would do nothing. Commands that come meanwhile are handled with these.
        self.shutdown_event.wait(max(0.0, self.set_time + SETTLE_TIME - time.monotonic()))
        messages = []
        while not self.commands.empty():  # Only this thread takes commands
            messages.append(self.commands.get())
        if not messages or self.shutdown_event.is_set():
            return  # Handled at an earlier wake-up, or closing
        with self.fresh_mixer() as mixer:
            if not mixer:
                return  # Closing
            publish = False
            for message in messages:
                self.log.debug(f'Received message: {message}')
                publish = self.handle_command(message, mixer) or publish
            # Read the mixer that was set: a new one may not have the change yet
            self.update_mixer(mixer, only_changes=not publish)

    def handle_command(self, message: dict, mixer) -> bool:
        """
        Do what a command from the main thread asks, with mixer.

        Return whether to publish the state even if it is the one stored.
        """
        command = message.get('command')
        if command == 'refresh':
            return True  # The caller reads the control after every message
        if command == 'request':
            return self.handle_request(message['volume'], message['mute'], mixer)
        if command == 'set_mute':
            set_value, convert, value = self.set_alsa_mute, bool, message.get('mute', False)
        elif command == 'set_volume':
            set_value, convert, value = self.set_alsa_volume, int, message.get('volume', 50)
        else:
            self.log.warning(f'Unknown command received: {command}')
            return False
        if type(value) not in (list, tuple):
            set_value(convert(value), mixer=mixer)
        elif all(item == value[0] for item in value):
            set_value(convert(value[0]), mixer=mixer)
        else:
            for channel, item in enumerate(value):
                set_value(convert(item), channel, mixer=mixer)
        self.set_time = time.monotonic()
        self.settling = True
        return True

    def handle_request(self, volume: list[int] | None, muted: bool | None, mixer) -> bool:
        """Set what a request changes, compared with mixer; return whether it set anything."""
        try:
            volume = volume_to_set(mixer.getvolume(), volume or [])
        except ValueError as error:
            self.log.warning(f'Ignoring the request: {error}')
            return False
        changed = False
        if volume is not None:
            changed = self.handle_command({'command': 'set_volume', 'volume': volume}, mixer)
        if muted is not None and self.read_muted(mixer) != muted:
            changed = self.handle_command({'command': 'set_mute', 'mute': muted}, mixer)
        return changed

    def run(self):
        """
        Monitor or initiate ALSA mixer events in thread worker, until close.

        If the mixer cannot be opened, or fails later (such as when its card is unplugged),
        set failed and trigger publish_guard, so that the owner sees the failure now.
        """
        try:
            failed = not self.monitor()
        except Exception as error:  # Any error ends the thread, so the owner must know
            failed = True
            if not self.shutdown_event.is_set():
                self.log.error(
                    f"Stopped monitoring '{self.control}' on device '{self.device}': {error!r}")
        if failed and not self.shutdown_event.is_set():
            with self.lock:
                self._failed = True
            if self.publish_guard:
                self.publish_guard.trigger()
        self.sel.close()
        os.close(self.read_fd)

    def monitor(self) -> bool:
        """Open the mixer and handle events until close; return False if it cannot be opened."""
        # Register the read pipe
        read_data = {'params': self.read_fd, 'callback': self.handle_message_event}
        self.sel.register(self.read_fd, selectors.EVENT_READ, data=read_data)
        if not self.register_mixer(self._control, self.device):
            return False
        self.update_mixer()

        # Event loop
        self.log.debug('Waiting for mixer events')
        while not self.shutdown_event.is_set():
            # Wait for events, without a timeout unless a change is settling
            ready_list = self.sel.select(SETTLE_TIME if self.settling else None)
            if not ready_list and self.settling:
                self.settling = False
                self.update_mixer(only_changes=True)
                continue

            for key, _ in ready_list:
                # Retrieve the stored data (mixer object and callback)
                stored = key.data
                callback = stored['callback']

                # Call the handler function
                callback(stored['params'])
        return True

    def close(self):
        """Clean up resources. Callable from main thread."""
        self.log.debug('Closing MixerThread.')
        # Set first, so that the thread knows a mixer event without a mixer is the closing
        self.shutdown_event.set()
        if self.mixer:
            self.log.debug('Closing mixer.')
            with self.lock:
                self.mixer = None
        os.close(self.write_fd)
