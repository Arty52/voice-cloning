from pathlib import Path

import pytest

from test_api import make_settings
from voice_cloning.voice_library import VoiceLibrary


def test_manifest_retention_survives_reload_and_rename(tmp_path: Path):
    settings = make_settings(tmp_path)
    library = VoiceLibrary(settings)
    voice = library.list_assets()[0]
    before = library.get_sample(voice.id)
    assert voice.cloud_retention == "normal"
    library.update_asset(voice.id, cloud_retention="never")
    library.update_asset(voice.id, name="Renamed")
    restored = VoiceLibrary(settings)
    assert restored.get_asset(voice.id).cloud_retention == "never"
    assert restored.get_sample(voice.id) == before


@pytest.mark.parametrize("value", ["invalid", "", "NORMAL"])
def test_invalid_retention_is_rejected(tmp_path, value):
    library = VoiceLibrary(make_settings(tmp_path))
    with pytest.raises(Exception, match="Invalid cloud retention"):
        library.update_asset(library.default_voice_id(), cloud_retention=value)
