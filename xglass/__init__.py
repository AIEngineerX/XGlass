"""XGlass — X-ray for X.

Finds accounts using someone else's profile picture, and separates
impersonators from fans.
"""
from .hashing import DEFAULT_THRESHOLD, distance, phash, reference_set
from .scan import ScanResult, scan
from .scoring import Signal, Verdict
from .sources import Profile, SourceError, fetch_image, fetch_profile

__version__ = "0.1.0"
__all__ = [
    "scan", "ScanResult", "Verdict", "Signal", "Profile", "SourceError",
    "fetch_profile", "fetch_image", "phash", "reference_set", "distance",
    "DEFAULT_THRESHOLD", "__version__",
]
