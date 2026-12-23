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
#

import logging
import threading

from alsa_gain_msgs.msg import AlsaGain, AlsaMute

from rcl_interfaces.msg import ParameterDescriptor
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile

from .mixer_thread import means_control, MixerThread


class MixerFailed(Exception):
    """The mixer control could not be opened, or failed later; the reason has been logged."""


class AlsaGainNode(Node):

    def __init__(self):
        super().__init__('alsa_gain_node')

        # Latched: a new subscriber that is also transient local gets the present state at once
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.gain_publisher = self.create_publisher(AlsaGain, 'alsa_gain', latched)
        self.mute_publisher = self.create_publisher(AlsaMute, 'alsa_mute', latched)
        self.gain_subscriber = self.create_subscription(
            AlsaGain,
            'alsa_gain_set',
            self.handle_set_gain,
            10
        )
        self.mute_subscriber = self.create_subscription(
            AlsaMute,
            'alsa_mute_set',
            self.handle_set_mute,
            10
        )

        # Declare and read ROS2 parameters for mixer control and device. control 'auto' (or
        # empty) chooses the device's main volume control, e.g. Master or Speaker; Name,index
        # names one of several controls of a name, e.g. Capture,1.
        self.declare_parameter('control', 'auto')
        self.declare_parameter('device', 'default')
        # Seconds between publications. Its type is dynamic to take an integer too, such as 2.
        self.declare_parameter(
            'publish_period', 5.0, ParameterDescriptor(dynamic_typing=True))
        self.control = self.get_parameter('control').value
        self.device = self.get_parameter('device').value
        publish_period = self.get_parameter('publish_period').value
        if type(publish_period) not in (int, float) or publish_period <= 0.0:
            message = f'publish_period must be a positive number, not {publish_period}'
            self.get_logger().error(message)
            raise ValueError(message)

        self.get_logger().info(
            f'Using mixer control={self.control}, device={self.device}'
        )

        # guard condition used to trigger publish on changes
        self.publish_guard = self.create_guard_condition(self.publish_state)
        # Initialize the ALSA Mixer object
        self.mixer_thread = MixerThread(
            self.control, self.device, self.publish_guard, log=self.get_logger())
        self.thread = threading.Thread(target=self.mixer_thread.run)
        self.thread.start()

        # Publish the gain and mute state every publish_period seconds, as well as when they change
        self.timer = self.create_timer(float(publish_period), self.refresh_state)

    def handle_set_gain(self, msg: AlsaGain):
        """Set the control's volume, leaving its mute state alone."""
        if not self.accepts(msg):
            return
        percent = list(msg.percent)
        self.get_logger().info(f'Received Set Gain Request: percent: {percent}')
        if not percent:
            self.get_logger().warning('Ignoring the request: it has no percent')
            return
        # The thread sets only what differs, to prevent excessive ALSA calls and ROS messages
        self.mixer_thread.request(volume=percent)

    def handle_set_mute(self, msg: AlsaMute):
        """Set the control's mute state, leaving its volume alone."""
        if not self.accepts(msg):
            return
        self.get_logger().info(f'Received Set Mute Request: muted: {msg.muted}')
        self.mixer_thread.request(muted=msg.muted)

    def accepts(self, msg: AlsaGain | AlsaMute) -> bool:
        """Tell whether a request can be handled now, and is for this device and control."""
        if not self.mixer_thread.ready:
            self.get_logger().warning('Mixer not ready yet, ignoring the request.')
            return False
        if msg.device == self.device and self.is_our_control(msg.control):
            return True
        # Not a warning, as the request may be for another node on the same topic
        self.get_logger().info(
            f"Ignoring a request for control '{msg.control}' on device '{msg.device}': this "
            f"node has control '{self.mixer_thread.control}' on device '{self.device}'",
            throttle_duration_sec=5.0)
        return False

    def is_our_control(self, control: str) -> bool:
        """
        Tell whether a request's control name means this node's control.

        That is the control, in any form parse_control takes (Capture, Capture,0 and
        'Capture',0 are one control), or with control 'auto', 'auto' (or empty).
        """
        return means_control(control, self.control, self.mixer_thread.control)

    def refresh_state(self):
        """Have the mixer thread read the control again, which then publishes its state."""
        if self.mixer_thread.ready:
            self.mixer_thread.refresh()
        else:
            self.publish_state()

    def publish_state(self):
        """Publish the control's gain and its mute state, each on its own topic."""
        if self.mixer_thread.failed:
            raise MixerFailed()
        if not self.mixer_thread.ready:
            self.get_logger().debug('Mixer not ready yet, skipping publish.')
            return
        control = self.mixer_thread.control
        volume = self.mixer_thread.volume
        muted = self.mixer_thread.muted
        self.gain_publisher.publish(
            AlsaGain(control=control, device=self.device, percent=volume))
        self.mute_publisher.publish(
            AlsaMute(control=control, device=self.device, muted=muted))
        self.get_logger().debug(f'Published gain: {volume}%, muted: {muted}')


def main(args=None):
    """Run alsa_gain_node. Return 1 if its parameters are invalid or the mixer cannot open."""
    # rclpy.init() is a context manager only from Kilted on, so shut down explicitly
    rclpy.init(args=args)
    node = None
    result = 0
    try:
        node = AlsaGainNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except ValueError:
        result = 1  # Invalid parameters, already logged
    except MixerFailed:
        node.get_logger().error(
            f"Cannot use control '{node.control}' on device '{node.device}', exiting")
        result = 1
    finally:
        if node is not None:
            # After Ctrl-C the ROS context is already shut down, and the node's logger can no
            # longer publish to /rosout, so the thread logs its closing to Python's logging
            node.mixer_thread.log = logging.getLogger('alsa_gain_node')
            node.mixer_thread.close()
            node.thread.join()
            node.destroy_node()
        rclpy.try_shutdown()
    return result
