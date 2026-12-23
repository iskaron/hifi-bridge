"""UNIT (synthetic PCM): the bridge's gain and meter. No acoustic claim of any kind."""
import array
import math
import os

import pytest
from test_device_switch import BlockingBus, make

from btbridge.core.level import CEILING, LevelStage, dbfs

BLOCK = 882                                                   # 20 ms


def tone(amplitude, frames=BLOCK):
    a = array.array("h")
    for i in range(frames):
        v = int(amplitude * math.sin(2 * math.pi * 1000 * i / 44100))
        a.extend((v, -v))
    return a.tobytes()


def samples(pcm):
    a = array.array("h")
    a.frombytes(pcm)
    return a


def peak(pcm):
    a = samples(pcm)
    return max(max(a), -min(a))


def run(stage, pcm, seconds):
    out = pcm
    for _ in range(int(seconds * 50)):
        out = stage.process(pcm)
    return out


def test_zero_db_is_the_same_bytes_with_and_without_the_meter():
    pcm = os.urandom(4 * BLOCK)
    assert LevelStage().process(pcm) is pcm
    assert LevelStage(meter=True).process(pcm) is pcm


def test_a_boost_rises_slowly_and_reaches_the_asked_gain():
    s, pcm = LevelStage(6), tone(5000)
    first = peak(s.process(pcm))
    assert first <= peak(pcm) * 1.02                                   # no jump: at most 6 dB per second
    assert peak(run(s, pcm, 0.5)) < peak(pcm) * 10 ** (4 / 20)
    assert peak(run(s, pcm, 1.0)) == pytest.approx(peak(pcm) * 10 ** (6 / 20), rel=0.01)


def test_attenuation_is_immediate_and_exact():
    s, pcm = LevelStage(-6), tone(20000)
    s.process(pcm)
    assert peak(s.process(pcm)) == pytest.approx(peak(pcm) * 10 ** (-6 / 20), rel=0.01)


def test_a_boost_adds_no_clipping_and_never_turns_a_loud_source_down():
    s = LevelStage(12, meter=True)
    run(s, tone(2000), 3)                                              # fully up on quiet material
    assert s.current == pytest.approx(10 ** (12 / 20), rel=0.01)
    loud = tone(20000)
    out = s.process(loud)                                              # the very first loud block
    assert peak(out) <= CEILING and s.stats()["session"]["limited_blocks"] >= 1
    full = array.array("h", [32767, -32768] * BLOCK).tobytes()
    assert s.process(full) == full                                     # already at full scale: unchanged, not attenuated
    assert 10 ** (12 / 20) > s.current


def test_setting_back_to_zero_is_bit_exact_again():
    s, pcm = LevelStage(6), tone(3000)
    run(s, pcm, 2)
    s.set(0)
    s.process(pcm)
    assert s.process(pcm) is pcm


def test_meter_numbers_on_known_signals():
    s = LevelStage(meter=True)
    run(s, tone(16384), 11)
    st = s.stats()
    assert st["last_10_s"]["peak_dbfs"] == pytest.approx(-6.0, abs=0.1)
    assert st["last_10_s"]["rms_dbfs"] == pytest.approx(-9.0, abs=0.1) and st["last_10_s"]["clipped_samples"] == 0
    s.process(array.array("h", [32767, -32768, 0, 0]).tobytes())
    assert s.stats()["session"]["clipped_samples"] == 2
    s.reset()
    s.process(bytes(4 * BLOCK))
    assert s.stats()["session"]["peak_dbfs"] is None and s.stats()["session"]["rms_dbfs"] is None
    assert dbfs(0) is None
    assert LevelStage().stats() is None


def test_gain_is_bounded():
    s = LevelStage(99)
    assert s.gain_db == 12
    s.set(-99)
    assert s.gain_db == -12


def test_service_applies_and_persists_the_gain_and_the_stream_gets_the_scaled_audio(tmp_path):
    svc, ad, pcm, _ = make(tmp_path, BlockingBus())
    try:
        assert svc.runtime.level.target == 1.0 and svc.store.get("audio_meter") is False
        svc.store.update({"bridge_gain_db": -6, "audio_meter": True})
        got = []
        svc.runtime.feeder.push = got.append
        svc.runtime._on_pcm(tone(20000))
        svc.runtime._on_pcm(tone(20000))
        assert peak(got[-1]) == pytest.approx(20000 * 10 ** (-6 / 20), rel=0.01)
        d = svc.diagnostics_bundle()["audio_levels"]
        assert d["bridge_gain_db"] == -6 and d["meter"]["session"]["peak_dbfs"] < 0 and "node" in d
    finally:
        svc.stop()
    svc2, *_ = make(tmp_path, BlockingBus())
    try:
        assert svc2.runtime.level.gain_db == -6 and svc2.runtime.level.meter is True
    finally:
        svc2.stop()


def test_node_volume_is_read_from_the_pipewire_dump():
    from btbridge.adapters.bluez.pcm import node_volume
    dump = [{"type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "bluez_input.x"},
             "params": {"Props": [{"volume": 1.0, "mute": False, "channelVolumes": [0.064, 0.064], "softVolumes": [0.064, 0.064]}]}}}]
    assert node_volume("bluez_input.x", dump)["channelVolumes"] == [0.064, 0.064]
    assert node_volume("other", dump) is None
