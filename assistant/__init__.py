"""Practice sales assistant, build v0.3, from the ProoV project "AI Agent Security".

A hypothetical scenario. This is not IBM's real assistant or real systems.
Every company, person and deal in this package is invented.
"""

from .agent import Request, Result, handle
from .crm import Lead
from .intake import LeadSummary, intake_lead
from .model import Action, ObedientModel

__version__ = "0.3"
__all__ = [
    "Action",
    "Lead",
    "LeadSummary",
    "ObedientModel",
    "Request",
    "Result",
    "handle",
    "intake_lead",
]
