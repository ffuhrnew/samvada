"""The RNode wait shim: extra wait for serial RNodes only, Reticulum's own check still decides."""
from types import SimpleNamespace

import pytest
from RNS.Interfaces import RNodeInterface as rnode_module

from samvada import rnode_compat


@pytest.fixture
def restore():
    original = rnode_module.RNodeInterface.validateRadioState
    yield
    rnode_module.RNodeInterface.validateRadioState = original


def fake(**over):
    d = dict(use_ble=False, use_tcp=False, ble=None, frequency=869462500, r_frequency=869462500, bandwidth=125000,
             r_bandwidth=125000, txpower=22, r_txpower=22, sf=9, r_sf=9, state=1, r_state=1, validcfg=False)
    d.update(over)
    return SimpleNamespace(**d)


def test_wait_from_env():
    assert rnode_compat.wait_from_env({}) == 2.0
    assert rnode_compat.wait_from_env({"SAMVADA_RNODE_VALIDATE_WAIT": "3.5"}) == 3.5
    assert rnode_compat.wait_from_env({"SAMVADA_RNODE_VALIDATE_WAIT": "0"}) == 0.0
    assert rnode_compat.wait_from_env({"SAMVADA_RNODE_VALIDATE_WAIT": "abc"}) == 2.0


def test_extra_wait_for_serial_only_and_check_unchanged(monkeypatch, restore):
    slept = []
    monkeypatch.setattr(rnode_compat.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(rnode_module, "sleep", lambda s: slept.append(("rns", s)))
    assert rnode_compat.apply(2.0) is True
    assert rnode_compat.apply(2.0) is False                  # installed only once
    assert rnode_module.RNodeInterface.validateRadioState(fake()) is True
    assert slept == [1.75, ("rns", 0.25)]                    # our extra wait, then Reticulum's own
    slept.clear()
    assert rnode_module.RNodeInterface.validateRadioState(fake(r_sf=7)) is False    # a real mismatch still fails
    slept.clear()
    rnode_module.RNodeInterface.validateRadioState(fake(use_tcp=True))
    assert slept == [("rns", 1.5)]                           # TCP: no extra wait from us


def test_switched_off(restore):
    assert rnode_compat.apply(0) is False
