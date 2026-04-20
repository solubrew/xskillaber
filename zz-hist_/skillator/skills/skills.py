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
from importlib.metadata import packages_distributions
import importlib.util
import pathlib

# ======================================3rd Party Library Modules=====================================================||

# ======================================Solutions Brewer Library Modules==============================================||
from kahndor import kahndor
from kahndor.logma import Logma
from squirl.objnql import txtonql

# ====================================================================================================================||
here = join(dirname(__file__), "")  # ||
log = True
logma = Logma(__name__)

# ====================================================================================================================||
pxcfg = join(here, "_data_", "skills.yaml")


def find_skill_folders():
    """Walk site-packages looking for skills/ subdirectories."""
    skills = []
    for path in __import__("site").getsitepackages():
        site = pathlib.Path(path)
        if not site.exists():
            continue
        for skills_dir in site.rglob("skills"):
            if skills_dir.is_dir():
                skills.append(skills_dir)
    return skills


class Skill(object):
    """"""

    def __init__(self, skill_name, skill_path, cfg=None):
        """"""
        self.config = kahndor.Instruct(pxcfg).select("Skill").override(cfg)
        self.name = skill_name
        self.path = skill_path
        self.instructions = None
        self.script = None

    def load_instructions(self):
        """"""
        text = next(txtonql.Doc(join(self.path, self.skill_name, "SKILL.md")).read()).dikt["text"]
        self.instructions = text
        return text

    def load_script(self):
        """"""
        # TODO may need to search for python script there doens't seem to be a standard
        script = next(txtonql.Doc(join(self.path, self.skill_name, "SKILL.py")).read()).dikt["text"]
        self.script = script
        return script


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
