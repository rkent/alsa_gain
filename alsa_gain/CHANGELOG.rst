^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
Changelog for package alsa_gain
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Forthcoming
-----------
* First release, split from https://github.com/rkent/audio2
* ``alsa_gain``: node that publishes an ALSA mixer control's volume on ``alsa_gain`` and its mute
  state on ``alsa_mute``, and sets them from requests on ``alsa_gain_set`` and ``alsa_mute_set``.
  It can choose the device's main volume control by itself, and exits if the device is removed
* ``list_controls``: list the mixer devices and their controls
* ``level_meter``: show a capture device's level in dBFS
* ``reset_control``: replace an ALSA user control, such as one made by ``softvol``
* Tutorials on the default controls, and on a sound card's own controls
* Contributors: R. Kent James
