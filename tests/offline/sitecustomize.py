import socket, ipaddress
_original = socket.socket.connect
_original_ex = socket.socket.connect_ex
def allowed(addr):
    if not isinstance(addr, tuple): return True
    try: return ipaddress.ip_address(addr[0]).is_loopback
    except ValueError: return addr[0] == "localhost"
def connect(self, addr):
    if not allowed(addr): raise OSError("External network disabled for tests")
    return _original(self, addr)
def connect_ex(self, addr):
    if not allowed(addr): return 111
    return _original_ex(self, addr)
socket.socket.connect = connect
socket.socket.connect_ex = connect_ex
