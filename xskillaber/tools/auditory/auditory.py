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
from xskillaber.tools.base import Tool
from thunderclap.thunderclap import Thunderclap

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", "thunderclap.yaml")


class AudioCaptureTool(Tool, Thunderclap):
    """"""

    def __init__(self):
        Tool.__init__(self)
        Thunderclap.__init__(self)
        self.config.override(kahndor.Instruct(pxcfg).select("AudioCaptureTool"))


class MicrophoneTool(AudioCaptureTool):
    """"""

    def __init__(self):
        super().__init__()
        self.config.override(kahndor.Instruct(pxcfg).select("MicrophoneTool"))


class AudioPlaybackTool(Tool):
    """"""

    def __init__(self, cfg=None):
        super().__init__()
        self.config.override(kahndor.Instruct(pxcfg).select("AudioPlaybackTool"))


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
