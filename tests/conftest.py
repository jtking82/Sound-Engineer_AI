import time

import pytest

from mixer.simulator import SimulatedX32
from mixer.x32 import X32Client


def wait_for(condition, timeout=2.0):
    """Wait until condition() is true (UDP messages take a moment to arrive)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


@pytest.fixture
def console():
    with SimulatedX32() as sim:
        yield sim


@pytest.fixture
def client(console):
    with X32Client(console.host, console.port) as c:
        assert wait_for(lambda: console.received), "client never reached the simulator"
        yield c


@pytest.fixture
def ipad(console):
    """A second client, standing in for the X32-Mix app on an iPad."""
    with X32Client(console.host, console.port) as c:
        yield c
