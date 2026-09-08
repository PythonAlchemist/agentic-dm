"""Reading a session transcript into the shape the graph can take.

WHAT IS LEFT IS THE PART THAT WAS RIGHT. Detecting Discord from Whisper from
plain text is real work and this module did it well. The NER pass that used to
sit on top of it -- writing entities and relationships from four hours of table
talk -- is gone: `campaign/transcripts.py` records what was said and scans it
with the same matcher the book goes through, and asserts nothing.
"""

from backend.transcript.models import ParsedTranscript, Speaker, TranscriptSegment
from backend.transcript.parser import TranscriptParser

__all__ = [
    "ParsedTranscript",
    "Speaker",
    "TranscriptSegment",
    "TranscriptParser",
]
