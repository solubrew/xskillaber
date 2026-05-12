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
from pyffice.pyffice import PyfficeCodex
from xskillaber.tools.base import Tool

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", ".yaml")

# import PyfficeCodex as a tool for creating various office documents


class CalendarTool(Tool):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("CalendarTool").override(cfg))


class CADTool(Tool):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("CalendarTool").override(cfg))


class EmailTool(Tool):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("EmailTool").override(cfg))


class PresentationTool(Tool):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("TextDocumentTool").override(cfg))


class SpreadSheetTool(Tool):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("TextDocumentTool").override(cfg))


class TextDocumentTool(Tool):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("TextDocumentTool").override(cfg))


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
