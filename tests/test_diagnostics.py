"""Interface report: texts an operator relies on."""
import logging
import os

from samvada import diagnostics as d


class RNodeInterface:
    def __init__(self, online: bool, port: str = "/dev/RNode") -> None:
        self.name, self.online, self.port = "RNode", online, port
        self.frequency, self.bandwidth, self.sf, self.cr, self.txpower = 869462500, 125000, 9, 5, 22


class LocalClientInterface:
    name, online = "local", True


def test_up_interface_shows_radio_settings(caplog):
    with caplog.at_level(logging.INFO, "samvada.interfaces"):
        assert d.log_interfaces([RNodeInterface(True), LocalClientInterface()], shared_client=False) == 1
    assert "interface up: RNode (RNodeInterface, /dev/RNode, 869.4625 MHz, BW 125 kHz, SF 9, CR 5, 22 dBm)" in caplog.text
    assert "1 of 1 interfaces up" in caplog.text and "local" not in caplog.text


def test_missing_device_is_named_and_warned(caplog, tmp_path):
    with caplog.at_level(logging.INFO, "samvada.interfaces"):
        assert d.log_interfaces([RNodeInterface(False, str(tmp_path / "gone"))], shared_client=False) == 0
    assert "not found" in caplog.text and "no active interface" in caplog.text


def test_permission_error_names_groups(tmp_path, monkeypatch):
    device = tmp_path / "tty"
    device.write_text("")
    monkeypatch.setattr(d.os, "access", lambda *_: False)
    hint = d.device_hint(str(device))
    assert "no permission" in hint and "mode" in hint and "is in groups" in hint


def test_usable_device_has_no_hint(tmp_path):
    device = tmp_path / "tty"
    device.write_text("")
    assert d.device_hint(str(device)) is None
    assert d.device_hint("COM3") is None


def test_shared_instance_is_not_reported_as_broken(caplog):
    with caplog.at_level(logging.INFO, "samvada.interfaces"):
        d.log_interfaces([], shared_client=True)
    assert "shared Reticulum instance" in caplog.text and "no active interface" not in caplog.text
