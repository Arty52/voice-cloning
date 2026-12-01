import asyncio
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from voice_cloning.voice_lab_client import VoiceLabClient
from voice_cloning.voice_recipes import AcousticSettings
from voice_lab.dsp import DspSettings, binary_path
from voice_lab.worker_contracts import ProcessRequest
from test_persistence import make_settings


@pytest.mark.parametrize("settings", [{}, {"pitchSemitones": -6}, {"formantSemitones": 3},
                                     {"brightnessDb": 6, "pace": .75}, {"pace": 1.25}])
def test_api_and_worker_acoustic_settings_match(settings):
    assert AcousticSettings.model_validate(settings).model_dump(by_alias=True) == DspSettings.model_validate(settings).model_dump()


@pytest.mark.parametrize("settings", [{"pitchSemitones": 7}, {"formantSemitones": -4}, {"brightnessDb": 7},
                                     {"pace": .7}, {"pace": float("nan")}, {"foo": 1}])
def test_api_and_worker_reject_same_invalid_settings(settings):
    for model in (AcousticSettings, DspSettings):
        with pytest.raises(ValidationError):
            model.model_validate(settings)


def test_stale_dsp_binary_is_rejected(tmp_path):
    (tmp_path / "dsp").mkdir()
    (tmp_path / "dsp" / "voice-dsp.so").write_bytes(b"invalid")
    (tmp_path / "dsp" / "build.json").write_text(json.dumps({"revision": "old"}))
    with pytest.raises(ValueError, match="Build the pinned"):
        binary_path(tmp_path)


def test_api_bypass_needs_no_worker_and_preserves_bytes(tmp_path):
    client = VoiceLabClient(make_settings(tmp_path))
    assert asyncio.run(client.process(b"raw source", AcousticSettings())) == b"raw source"



def test_encoded_audio_limit_is_checked_before_decoding(monkeypatch):
    from voice_lab.worker_contracts import SourceAudio
    audio = SourceAudio(sha256="a" * 64, audio="A" * 12)
    def unexpected(*args, **kwargs):
        raise AssertionError("Oversized audio must not be decoded")
    monkeypatch.setattr("voice_lab.worker_contracts.base64.b64decode", unexpected)
    with pytest.raises(ValueError, match="size limit"):
        audio.decode(max_bytes=3)


def test_process_unavailable_error_describes_dsp_setup(tmp_path):
    import httpx
    from test_voice_lab_client import transport_client
    from voice_cloning.voice_lab_client import VoiceLabError
    client = transport_client(tmp_path, lambda _: httpx.Response(503))
    with pytest.raises(VoiceLabError, match="Build the native acoustic processor"):
        asyncio.run(client.process(b"audio", AcousticSettings(pitch_semitones=1)))
