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

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")

# build a video/image generation and playback tool
# have a continous stream of images/videos with injectable contextual data and then general base data
# be able to redirect that stream from a default screen to any user screen or split to multiple screens based on
# permission sets


class ImageAnalyzerTool(Tool):
    def __init__(self, cfg=None):
        icfg = {}
        Tool.__init__(self, icfg)
        self.config.override(kahndor.Instruct(pxcfg).select("ImageAnalyzerTool").override(cfg))


class ImageGeneratorTool(Tool):
    def __init__(self, cfg=None):
        icfg = {}
        Tool.__init__(self, icfg)
        self.config.override(kahndor.Instruct(pxcfg).select("VisualTool").override(cfg))


class ImagePlaybackTool(Tool):
    def __init__(self, cfg=None):
        icfg = {}
        Tool.__init__(self, icfg)
        self.config.override(kahndor.Instruct(pxcfg).select("VisualTool").override(cfg))


class VideoGeneratorTool(Tool):
    def __init__(self, cfg=None):
        icfg = {}
        Tool.__init__(self, icfg)
        self.config.override(kahndor.Instruct(pxcfg).select("VisualTool").override(cfg))


class VisionInputTool(Tool):
    def __init__(self, cfg=None):
        icfg = {}
        Tool.__init__(self, icfg)
        self.config.override(kahndor.Instruct(pxcfg).select("VisualTool").override(cfg))


class VideoPlaybackTool(Tool):
    def __init__(self, cfg=None):
        icfg = {}
        Tool.__init__(self, icfg)
        self.config.override(kahndor.Instruct(pxcfg).select("VisualTool").override(cfg))


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
