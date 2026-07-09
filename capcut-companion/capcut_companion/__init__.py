"""capcut-companion: prepare a CapCut project from raw footage.

Pipeline: transcribe -> analyze (Claude) -> resolve card images -> build draft -> report.
The tool only ever creates new drafts; it never modifies an existing CapCut project.
"""

__version__ = "0.1.0"
