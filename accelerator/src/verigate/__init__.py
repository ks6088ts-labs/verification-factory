"""verigate: a declarative, layered test oracle and evidence toolkit for AI-assisted migration verification.

Exploration (agents), judgement (this oracle) and approval (humans) are separated by boundaries derived from a domain pack:
a JSON specification of rules, a reference model and checks. The engine is domain-neutral; packs carry the domain.
"""

from verigate.engine import Finding, LayerResult, Oracle, qualify
from verigate.expr import SpecError
from verigate.spec import Pack, load_pack, validate_pack

__all__ = ["Finding", "LayerResult", "Oracle", "Pack", "SpecError", "load_pack", "qualify", "validate_pack"]
__version__ = "0.2.0"
