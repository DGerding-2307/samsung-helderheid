"""Bluetooth is hier niet nodig; de standaardfixture past niet bij elke habluetooth."""

import pytest


@pytest.fixture(name="mock_bluetooth_adapters")
def mock_bluetooth_adapters_fixture():
    return
