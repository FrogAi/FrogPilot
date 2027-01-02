#!/usr/bin/env python3
import importlib

from openpilot.system.manager.process import NativeProcess
from openpilot.system.manager.process_config import managed_processes

modules = [process.module for process in managed_processes.values() if process.enabled and not isinstance(process, NativeProcess)]
for module in ["openpilot.system.manager.manager", *modules]:
  importlib.import_module(module)
