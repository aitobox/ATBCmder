# atbcmder/tests/test_session_cache.py
import pytest
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.base_network import BaseNetworkVFS

class DummyVFS(BaseNetworkVFS):
    def connect(self):
        self._connected = True
        self._close_called = False
        return True
    def close(self): 
        self._connected = False
        self._close_called = True
    def listdir(self, path=""): return []
    def stat(self, path): return None
    def download(self, r, l): return True
    def upload(self, l, r): return True
    def rmdir(self, path): return True
    def remove(self, path): return True
    def mkdir(self, path): return True
    def rename(self, old, new): return True

class FailsConnectDummyVFS(DummyVFS):
    def connect(self):
        return False

@pytest.fixture
def dummy_drivers():
    import atbcmder.vfs.registry as reg
    # Use public API for registration
    reg.register_driver("dummy", DummyVFS)
    reg.register_driver("fails", FailsConnectDummyVFS)
    yield
    reg._DRIVER_REGISTRY.pop("dummy", None)
    reg._DRIVER_REGISTRY.pop("fails", None)

def test_session_cache(dummy_drivers):
    cache = VFSSessionCache
    cache.close_all()
    assert len(cache._sessions) == 0

    driver1 = cache.get_or_connect("vfs://dummy://user@host/path")
    assert driver1 is not None
    assert cache.get_or_connect("vfs://dummy://user@host/other") is driver1
    
    assert cache.get_or_connect("invalid_url") is None
    assert cache.get_or_connect("vfs://fails://user@host/path") is None
    
    # Edge case: create_driver returns None (unregistered scheme)
    assert cache.get_or_connect("vfs://unregistered://user@host/path") is None

    # Edge case: cached driver is not connected, get_or_connect should create new one
    driver1.close()  # Set connected to False
    assert driver1.is_connected is False
    driver2 = cache.get_or_connect("vfs://dummy://user@host/path")
    assert driver2 is not None
    assert driver2 is not driver1
    assert driver2.is_connected is True

    cache.close_all()
    assert len(cache._sessions) == 0
    assert driver2._close_called

