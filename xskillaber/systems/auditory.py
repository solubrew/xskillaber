# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
        docid:
        name:
        description: >
        version: 0.0.0.0.0.0
        authority: filesystem
        security: seclvl2
        <(WT)>: -32
"""

# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
from os.path import abspath, dirname, join
import datetime as dt

# ======================================3rd Party Library Modules=====================================================||

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from xskillaber.systems.systems import System
from xskillaber.tools.auditory import MicrophoneTool, AudioPlaybackTool
from thunderclap.thunderclap import Thunderclap

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")


class AuditorySystem(System):
    """"""

    def __init__(self, name: str, **kwargs):
        """"""
        super().__init__(name, **kwargs)
        self.provider = None
        self.audio_capture = None
        self.audio_playback = None
        self.thunderclap = Thunderclap()

    def _connect_provider(self, provider):
        """"""
        self.provider = provider

    def _connect_capture_tool(self):
        self.audio_capture = MicrophoneTool()

    def _connect_playback_tool(self):
        self.audio_playback = AudioPlaybackTool()

    def listen(self):
        """"""
        input_message = self.transcribe(self.audio_capture.record())
        return input_message

    async def run(self):
        input_message = await self.listen()
        self.speak(self._get_response(input_message))

    def speak(self, response: str, **kwargs):
        """"""
        self.audio_playback.play(response, **kwargs)

    def transcribe(self, audio_file: str, **kwargs):
        """"""
        message = self.thunderclap.transcribe(audio_file, **kwargs)
        return message

    def set_mode(self, mode):
        """
        The AuditorySystem can be in one of the following modes:
            Listen and Respond: "listen"
            Record: "record"
            Respond only on Activation word sequence: "respond"
        """
        AuditorySystemModes.mode = mode

    async def _get_response(self, message):
        """"""
        # build context around message
        response = await self.provider.process(message)
        return response


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
