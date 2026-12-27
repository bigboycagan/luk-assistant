"""Keys for a language model on the internet. They live in the Windows Credential Manager and in no file."""
import ctypes
from ctypes import wintypes
from urllib.parse import urlparse


class _Credential(ctypes.Structure):
    _fields_ = [("flags", wintypes.DWORD), ("type", wintypes.DWORD), ("target", wintypes.LPWSTR), ("comment", wintypes.LPWSTR), ("written", wintypes.FILETIME),
                ("size", wintypes.DWORD), ("blob", ctypes.c_void_p), ("persist", wintypes.DWORD), ("count", wintypes.DWORD), ("attributes", ctypes.c_void_p),
                ("alias", wintypes.LPWSTR), ("user", wintypes.LPWSTR)]


_api = ctypes.WinDLL("advapi32", use_last_error=True)
_api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_Credential))]
_api.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
_api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_api.CredFree.argtypes = [ctypes.c_void_p]


def _place(address: str) -> str:
    return f"LUK/{urlparse(address).netloc.lower()}"  # a key belongs to one server, and is never sent to another


def keep(address: str, key: str) -> None:
    if not key:
        _api.CredDeleteW(_place(address), 1, 0)
        return
    data = key.encode("utf-16-le")
    blob = ctypes.create_string_buffer(data, len(data))
    entry = _Credential(type=1, target=_place(address), size=len(data), blob=ctypes.cast(blob, ctypes.c_void_p), persist=2, user="LUK")
    if not _api.CredWriteW(ctypes.byref(entry), 0):
        raise OSError(ctypes.get_last_error(), "Windows did not keep the key")


def key(address: str) -> str:
    found = ctypes.POINTER(_Credential)()
    if not _api.CredReadW(_place(address), 1, 0, ctypes.byref(found)):
        return ""
    try:
        return ctypes.string_at(found.contents.blob, found.contents.size).decode("utf-16-le")
    finally:
        _api.CredFree(found)
