class VoiceLabError(RuntimeError):
    """Any Voice Lab failure with a message suitable for the user."""


class VoiceLabUnavailable(VoiceLabError):
    """The isolated OpenVoice/MeloTTS environment is not installed or not working."""


class ConsentRequired(VoiceLabError):
    """A voice profile cannot be created without a recorded consent basis."""
