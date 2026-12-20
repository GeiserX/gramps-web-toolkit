"""Shared Presentation canvas order only. Does not decide access or fetch any URL."""
from __future__ import annotations


def ordered_canvases(manifest: dict, *, require_one_sequence: bool = False):
    """Return (Presentation major, original canvas rows), in the manifest's order.

    Old readers use the first sequence, as before. A public-profile reader can
    require an unambiguous sequence and must still validate the selected raw row,
    destination and archive-specific access evidence before any image request.
    """
    if 'sequences' not in manifest:
        return 3, manifest.get('items', [])
    sequences = manifest['sequences']
    if require_one_sequence and (not isinstance(sequences, list) or len(sequences) != 1
                                 or not isinstance(sequences[0], dict)):
        raise ValueError('ambiguous Presentation 2 sequence')
    return 2, (sequences or [{}])[0].get('canvases', [])
