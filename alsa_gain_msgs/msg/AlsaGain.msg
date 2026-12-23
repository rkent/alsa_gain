# Represents the gain of a particular Alsa audio control
string control    # the volume control: its name, or Name,index for one of several controls of
                  # that name (Capture,1 for what amixer reports as 'Capture',1)
string device     # the alsa device name that contains the control
int32[] percent   # gain expressed as percent of full scale [0 - 100] per channel
bool muted        # is the control muted? For a capture control, true when its capture switch
                  # is off (recording off)
