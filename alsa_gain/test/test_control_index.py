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

"""Tests of control names with an index, such as Capture,1, without sound hardware."""

from alsa_gain.mixer_thread import control_name, means_control, parse_control
import pytest


@pytest.mark.parametrize('control, parsed', [
    ('Master', ('Master', 0)),
    ('Capture,1', ('Capture', 1)),
    ('Capture,0', ('Capture', 0)),
    ("'Capture',1", ('Capture', 1)),
    ("'Input Source'", ('Input Source', 0)),
    ("'Input Source',1", ('Input Source', 1)),
    ('Input Source,1', ('Input Source', 1)),
    ('PGA30.0 30', ('PGA30.0 30', 0)),  # a number, but no comma
    (' Capture,1 ', ('Capture', 1)),
    ('auto', ('auto', 0)),
])
def test_parse_control(control, parsed):
    assert parse_control(control) == parsed


def test_control_name():
    assert control_name('Capture', 0) == 'Capture'
    assert control_name('Capture', 1) == 'Capture,1'
    assert parse_control(control_name('Input Source', 1)) == ('Input Source', 1)


@pytest.mark.parametrize('requested, configured, control, means', [
    ('Capture', 'Capture', 'Capture', True),
    ('Capture,0', 'Capture', 'Capture', True),
    ("'Capture',0", 'Capture', 'Capture', True),
    ('Capture,1', 'Capture', 'Capture', False),
    ('Capture,1', 'Capture,1', 'Capture,1', True),
    ("'Capture',1", 'Capture,1', 'Capture,1', True),
    ('Capture', 'Capture,1', 'Capture,1', False),
    ('Master', 'Capture', 'Capture', False),
    # With control auto: auto, empty, or the control chosen
    ('auto', 'auto', 'Master', True),
    ('', 'auto', 'Master', True),
    ('Master', 'auto', 'Master', True),
    ('Speaker', 'auto', 'Master', False),
    # auto means only the automatic choice
    ('auto', 'Master', 'Master', False),
])
def test_means_control(requested, configured, control, means):
    assert means_control(requested, configured, control) == means
