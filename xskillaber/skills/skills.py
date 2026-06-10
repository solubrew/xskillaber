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
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from enum import Enum
# ======================================3rd Party Library Modules=====================================================||
from pydantic import BaseModel, ValidationError, Field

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
        site = Path(path)
        if not site.exists():
            continue
        for skills_dir in site.rglob("skills"):
            if skills_dir.is_dir():
                skills.append(skills_dir)
    return skills


class SkillStatus(str, Enum):
    """Skill installation status."""

    INSTALLED = "installed"
    AVAILABLE = "available"
    MISSING_DEPS = "missing_deps"
    ERROR = "error"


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


class Skill(BaseModel):
    """Skill model for skillator system."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    version: str
    description: Optional[str] = None
    status: SkillStatus = SkillStatus.AVAILABLE
    location: str  # Path to skill directory
    dependencies: List[str] = Field(default_factory=list)
    tools: List[str] = Field(default_factory=list)  # Tool names provided by skill
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
