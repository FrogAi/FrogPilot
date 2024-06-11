import fcntl
import gzip
import hashlib
import json
import jwt
import requests
import time

from cryptography.hazmat.primitives.serialization import load_pem_private_key
from dataclasses import asdict
from jwt.utils import base64url_encode

from openpilot.common.time import system_time_valid
from openpilot.system.hardware import HARDWARE
from openpilot.system.version import get_build_metadata

from openpilot.frogpilot.common import frogpilot_paths

API_HOST = "https://api.frogpilot.com"
API_VERSION = "v2"

MAX_PLAIN_BYTES = 500

REQUEST_TIMEOUT = 25
RETRY_DELAY = 60
RETRY_DELAY_MAX = 60 * 60


class FrogPilotAPI:
  def __init__(self, params):
    self.next_sign_up = 0.0

    self.params = params

    self.session = requests.Session()
    del self.session.headers["Accept"]
    del self.session.headers["Connection"]

  def register(self):
    with open(frogpilot_paths.api_lock_path(), "w") as lock:
      fcntl.flock(lock, fcntl.LOCK_EX)

      return self.sign_up()

  def request(self, method, endpoint, body=None):
    token = self.params.get("FrogPilotApiToken", encoding="utf-8")

    if token is None:
      raise RuntimeError("This device isn't signed up with FrogPilot.")

    response = self.send(method, endpoint, f"Bearer {token}", body)

    if response.status_code != 401:
      return response

    with open(frogpilot_paths.api_lock_path(), "w") as lock:
      fcntl.flock(lock, fcntl.LOCK_EX)

      if self.params.get("FrogPilotApiToken", encoding="utf-8") == token:
        self.params.remove("FrogPilotRegistration")

        if self.sign_up() and self.params.get("FrogPilotApiToken", encoding="utf-8") == token:
          self.params.remove("FrogPilotApiToken")

      new_token = self.params.get("FrogPilotApiToken", encoding="utf-8")

    if new_token in (None, token):
      return response

    return self.send(method, endpoint, f"Bearer {new_token}", body)

  def send(self, method, endpoint, authorization, body):
    headers = {"Authorization": authorization}

    if body is not None and len(body) > MAX_PLAIN_BYTES:
      body = gzip.compress(body)
      headers["Content-Encoding"] = "gzip"

    url = f"{API_HOST}/{API_VERSION}/{endpoint}"

    # requests' own certificate file takes a C3X 130 ms of processor time to read for every new connection
    return self.session.request(method, url, data=body, headers=headers, timeout=REQUEST_TIMEOUT, verify=frogpilot_paths.SSL_CERTS_DIR)

  def sign_up(self):
    key_path = frogpilot_paths.private_key_path()
    public_key_path = key_path.with_suffix(".pub")

    if not (key_path.is_file() and public_key_path.is_file()):
      return True

    build_metadata = asdict(get_build_metadata())
    release_notes = build_metadata["openpilot"].pop("release_notes")
    build_metadata["openpilot"]["release_notes_sha256"] = hashlib.sha256(release_notes.encode()).hexdigest()

    payload = {
      "build_metadata": build_metadata,
      "device_type": HARDWARE.get_device_type(),
      "os_version": HARDWARE.get_os_version(),
      "public_key": public_key_path.read_text(),
    }

    registration_hash = hashlib.sha256(json.dumps(payload).encode()).hexdigest()

    if self.params.get("FrogPilotApiToken") is not None and self.params.get("FrogPilotRegistration", encoding="utf-8") == registration_hash:
      return True

    if not system_time_valid():
      raise RuntimeError("The system time isn't valid.")

    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()

    key = load_pem_private_key(key_path.read_bytes(), password=None, unsafe_skip_rsa_key_validation=True)

    timestamp = int(time.time())

    signature = jwt.get_algorithm_by_name("RS256").sign(f"/{API_VERSION}/register\n{timestamp}\n".encode() + body, key)

    response = self.send("POST", "register", f"FrogPilot {timestamp}.{base64url_encode(signature).decode()}", body)

    if response.status_code != 200:
      if "Retry-After" in response.headers:
        self.next_sign_up = time.monotonic() + int(response.headers["Retry-After"])

        return False

      return 400 <= response.status_code < 500 and response.status_code not in (408, 429)

    answer = response.json()

    self.params.put("FrogPilotApiToken", answer["pass"])
    self.params.put("FrogPilotDongleId", answer["device_id"])
    self.params.put("FrogPilotRegistration", registration_hash)

    return True
