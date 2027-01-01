#!/usr/bin/env bash
set -e

git clean --force -x -- "*.a" "*.o" "*.os" "*.pyc" .sconsign.dblite
rm openpilot/selfdrive/modeld/models/*.onnx

touch prebuilt
