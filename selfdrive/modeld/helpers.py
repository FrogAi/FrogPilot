import sys
from pathlib import Path

from openpilot.system.hardware import AGNOS

MODELS_DIR = Path(__file__).resolve().parent / 'models'


def load_oob(path):
  from tinygrad import Context
  device = 'QCOM' if AGNOS else 'METAL' if sys.platform == 'darwin' else 'CPU:LLVM'
  with Context(DEV=device):
    from tinygrad_repo.examples.openpilot.helpers import load_pickle
    return load_pickle(path, out_of_band=True)
