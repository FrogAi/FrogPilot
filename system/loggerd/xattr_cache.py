import os
import errno

_cached_attributes: dict[tuple, bytes | None] = {}

def getxattr_uncached(path: str, attr_name: str) -> bytes | None:
  try:
    return os.getxattr(path, attr_name)
  except OSError as e:
    # ENODATA means attribute hasn't been set
    if e.errno == errno.ENODATA:
      return None
    raise

def getxattr(path: str, attr_name: str) -> bytes | None:
  key = (path, attr_name)
  if key not in _cached_attributes:
    _cached_attributes[key] = getxattr_uncached(path, attr_name)
  return _cached_attributes[key]

def setxattr(path: str, attr_name: str, attr_value: bytes) -> None:
  _cached_attributes.pop((path, attr_name), None)
  return os.setxattr(path, attr_name, attr_value)
