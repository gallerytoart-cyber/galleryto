import socket
import pytest

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*args,**kwargs):
        raise AssertionError("Network forbidden in offline tests")
    monkeypatch.setattr(socket,"create_connection",denied)
