import fcntl
import gzip
import io
import json
import jwt
import requests

from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
from jwt.utils import base64url_decode
from requests.adapters import HTTPAdapter

from openpilot.common.params import Params
from openpilot.common.test import Mocker, OpenpilotTestCase
from openpilot.common.version import BuildMetadata, OpenpilotMetadata

from openpilot.frogpilot.common import frogpilot_api, frogpilot_paths

BUILD_METADATA = BuildMetadata(channel="Frog\N{FROG FACE}",
                               openpilot=OpenpilotMetadata(build_style="unknown", git_commit="0123abcd", git_commit_date="date", git_origin="origin",
                                                           is_dirty=False, release_notes="Version 1.0.0 \N{FROG FACE}", version="1.0.0"))


def key_pair(algorithm, private_key):
  private_pem = private_key.private_bytes(Encoding.PEM, PrivateFormat.TraditionalOpenSSL, NoEncryption()).decode()
  public_pem = private_key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()

  return algorithm, private_pem, public_pem


class TestFrogPilotAPI(OpenpilotTestCase):
  def setUp(self):
    super().setUp()

    self.content = b'{"device_id": "0123456789abcdef", "pass": "PASS"}'

    self.answers = []
    self.requests = []

    self.params = Params()

    self.client = frogpilot_api.FrogPilotAPI(self.params)

    mocker = Mocker(self.addCleanup)
    mocker.patch.object(frogpilot_api, "get_build_metadata", return_value=BUILD_METADATA)
    self.get_key_pair = mocker.patch.object(frogpilot_api, "get_key_pair", return_value=key_pair("ES256", ec.generate_private_key(ec.SECP256R1())))
    self.system_time_valid = mocker.patch.object(frogpilot_api, "system_time_valid", return_value=True)
    self.transport = mocker.patch.object(HTTPAdapter, "send", autospec=True, side_effect=self.answer)

  def answer(self, adapter, request, **kwargs):
    self.requests.append(request)

    response = requests.Response()
    response.raw = io.BytesIO(self.content.replace(b"PASS", b"pass%d" % self.transport.call_count))
    response.status_code = self.answers.pop(0)

    return response

  def replace_token_before_lock(self, mocker):
    mocker.patch.object(fcntl, "flock", side_effect=lambda lock, operation: self.params.put("FrogPilotApiToken", "replaced", block=True))

  def sign_up(self):
    self.answers = [200]

    assert self.client.register()

    self.requests.clear()

    return self.params.get("FrogPilotApiToken")

  def test_broken_answer(self):
    self.params.put("FrogPilotApiToken", "old", block=True)
    self.answers = [200]
    self.content = b"{}"

    with self.assertRaises(KeyError):
      self.client.register()

    assert self.params.get("FrogPilotApiToken") == "old"

  def test_changed_device(self, mocker):
    token = self.sign_up()
    mocker.patch.object(frogpilot_api.HARDWARE, "get_os_version", return_value="12.9")

    assert self.sign_up() != token

  def test_invalid_clock(self):
    self.system_time_valid.return_value = False

    with self.assertRaises(RuntimeError):
      self.client.register()

  def test_missing_token(self):
    self.sign_up()
    self.params.remove("FrogPilotApiToken")

    assert self.sign_up() is not None

  def test_no_key(self):
    self.get_key_pair.return_value = (None, None, None)

    assert self.client.register()

  def test_no_token(self):
    with self.assertRaises(RuntimeError):
      self.client.request("GET", "feature")

  def test_packed_body(self):
    self.sign_up()
    self.answers = [200, 200]

    for size in (500, 501):
      self.client.request("POST", "feature", b"0" * size)

    plain, packed = self.requests

    assert plain.body == b"0" * 500
    assert "Content-Encoding" not in plain.headers
    assert gzip.decompress(packed.body) == b"0" * 501
    assert packed.headers["Content-Encoding"] == "gzip"

  def test_payload(self, mocker):
    mocker.patch.object(frogpilot_api.HARDWARE, "get_device_type", return_value="mici")
    mocker.patch.object(frogpilot_api.HARDWARE, "get_os_version", return_value="12.8")
    self.answers = [200]

    self.client.register()

    payload = {
      "build_metadata": {
        "channel": "Frog\N{FROG FACE}",
        "openpilot": {
          "build_style": "unknown",
          "git_commit": "0123abcd",
          "git_commit_date": "date",
          "git_origin": "origin",
          "is_dirty": False,
          "release_notes_sha256": "b96f421bf1003ea56790bfb46b64179206fa93de0a471d58a9afad1f12f18e4c",
          "version": "1.0.0",
        },
      },
      "device_type": "mici",
      "os_version": "12.8",
      "public_key": self.get_key_pair()[2],
    }
    assert self.requests[0].url == "https://api.frogpilot.com/v2/register"
    assert gzip.decompress(self.requests[0].body) == json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()

  def test_refused_request(self):
    self.sign_up()
    self.answers = [403]

    assert self.client.request("GET", "feature").status_code == 403

  def test_register_answers(self):
    self.params.put("FrogPilotApiToken", "old", block=True)

    for status, finished in ((409, True), (429, False), (499, True), (500, False)):
      with self.subTest(status=status):
        self.answers = [status]

        assert self.client.register() == finished
        assert self.params.get("FrogPilotApiToken") == "old"

  def test_rejected_token(self):
    old_token = self.sign_up()
    self.answers = [401, 200, 200]

    response = self.client.request("POST", "feature", b"{}")

    first, _, second = self.requests
    new_token = self.params.get("FrogPilotApiToken")

    assert response.status_code == 200
    assert new_token != old_token

    for request, token in ((first, old_token), (second, new_token)):
      assert (request.body, request.method, request.url) == (b"{}", "POST", "https://api.frogpilot.com/v2/feature")
      assert request.headers == {
        "Accept-Encoding": requests.utils.DEFAULT_ACCEPT_ENCODING,
        "Authorization": f"Bearer {token}",
        "Content-Length": "2",
        "User-Agent": requests.utils.default_user_agent(),
      }

  def test_rejected_token_refused(self):
    self.sign_up()
    self.answers = [401, 403]

    assert self.client.request("GET", "feature").status_code == 401
    assert self.params.get("FrogPilotApiToken") is None

  def test_rejected_token_replaced(self, mocker):
    self.sign_up()
    self.replace_token_before_lock(mocker)
    self.answers = [401, 200]

    assert self.client.request("GET", "feature").status_code == 200
    assert self.requests[1].headers["Authorization"] == "Bearer replaced"

  def test_rejected_token_twice(self):
    self.sign_up()
    self.answers = [401, 200, 401]

    assert self.client.request("GET", "feature").status_code == 401

  def test_rejected_token_unavailable(self):
    token = self.sign_up()
    self.answers = [401, 503]

    assert self.client.request("GET", "feature").status_code == 401
    assert self.params.get("FrogPilotApiToken") == token
    assert self.sign_up() != token

  def test_signature(self, mocker):
    ec_key = ec.generate_private_key(ec.SECP256R1())
    rsa_key = rsa.generate_private_key(key_size=2048, public_exponent=65537)
    mocker.patch.object(frogpilot_api.time, "time", return_value=1234567890.9)

    for algorithm, private_key in (("ES256", ec_key), ("RS256", rsa_key)):
      with self.subTest(algorithm=algorithm):
        self.get_key_pair.return_value = key_pair(algorithm, private_key)
        self.answers = [200]

        self.client.register()

        request = self.requests.pop()

        timestamp, signature = request.headers["Authorization"].split(".")

        message = b"/v2/register\n1234567890\n" + gzip.decompress(request.body)

        assert timestamp == "FrogPilot 1234567890"
        assert "=" not in signature
        assert jwt.get_algorithm_by_name(algorithm).verify(message, private_key.public_key(), base64url_decode(signature))

  def test_signed_up_elsewhere(self, mocker):
    self.sign_up()
    self.params.remove("FrogPilotApiToken")
    self.replace_token_before_lock(mocker)

    assert frogpilot_api.FrogPilotAPI(self.params).register()

  def test_storage(self, mocker):
    put = mocker.patch.object(self.params, "put", wraps=self.params.put)

    self.sign_up()

    assert self.params.get("FrogPilotDongleId") == "0123456789abcdef"
    assert put.call_args.args[0] == "FrogPilotRegistration"

  def test_transport(self):
    self.sign_up()

    assert self.transport.call_args.kwargs["timeout"] == frogpilot_api.REQUEST_TIMEOUT
    assert self.transport.call_args.kwargs["verify"] == frogpilot_paths.SSL_CERTS_DIR
