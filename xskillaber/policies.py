# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
    docid:
    name:
    description: >
        policy level control of skill/tool execution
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

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", "policies.yaml")


class Policy(object):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config = kahndor.Instruct(pxcfg).select("Policy").override(cfg)
        self.max_tools = self.config.get("max_tools", 50)
        self.risk_level = self.config.get("risk_level", 0)

    def allowed_tools(self):
        """"""
        return self.config.get("allowed_tools", [])


class EvaluationAgentPolicy(Policy):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("EvaluationAgentPolicy").override(cfg))
        self.risk_level = self.config.get("risk_level", 8)


class ExecutionAgentPolicy(Policy):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("ExecutionAgentPolicy").override(cfg))
        self.risk_level = self.config.get("risk_level", 10)


class PlanningAgentPolicy(Policy):
    """"""

    def __init__(self, cfg=None):
        """"""
        self.config.override(kahndor.Instruct(pxcfg).select("PlanningAgentPolicy").override(cfg))
        self.risk_level = self.config.get("risk_level", 3)


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
