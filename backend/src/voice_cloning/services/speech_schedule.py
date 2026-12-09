"""Pure identity grouping and source snapshots for resumable speech jobs."""
from hashlib import sha256
import json

from ..providers import ProviderError


def voice_identity(library, voice_id):
    asset = library.get_asset(voice_id)
    definition = asset.voice_definition
    if definition is None:
        return "elevenlabs:" + asset.sha256
    if definition.provider_binding:
        return "bound:" + definition.provider_binding.voice_id
    if definition.engine == "elevenlabs":
        return "elevenlabs:" + definition.sources[0].sha256
    return "local:" + asset.id


def source_fingerprint(library, voice_id):
    asset = library.get_asset(voice_id)
    if asset.voice_definition:
        definition = asset.voice_definition
        for source in definition.sources:
            if library.get_sample(source.voice_id).sha256 != source.sha256:
                raise ProviderError("A voice recipe source changed. Start a new generation with an updated voice.", 409, code="voice_source_changed")
        return sha256(json.dumps(definition.payload(), sort_keys=True).encode()).hexdigest()
    return library.get_sample(voice_id).sha256


def grouped_segments(segments, library, resident_hashes=()):
    groups = {}
    for segment in segments:
        if segment.status != "success":
            groups.setdefault(voice_identity(library, segment.voice_id), []).append(segment)
    # Python's stable sort preserves first appearance within each residency tier.
    keys = sorted(groups, key=lambda key: not (key.startswith("bound:") or key.removeprefix("elevenlabs:") in resident_hashes))
    return tuple(segment for key in keys for segment in groups[key])
