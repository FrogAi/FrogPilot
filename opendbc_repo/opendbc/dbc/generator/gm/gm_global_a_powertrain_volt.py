#!/usr/bin/env python3
import os


def generate():
  gm_path = os.path.dirname(os.path.realpath(__file__))

  with open(os.path.join(gm_path, "_community.dbc"), encoding="utf-8") as file_in:
    community = file_in.read()

  with open(os.path.join(gm_path, "gm_global_a_powertrain.dbc"), encoding="utf-8") as file_in:
    dbc = file_in.read()

  # OPGM's scale for a Volt's pedal, not measured
  community = community.replace("(0.125677,-75.909)", "(0.2777778,-96.111115)").replace("(0.251976,-76.601)", "(0.120853074,-79.15877)")

  return {
    "_community_volt.dbc": community,
    "gm_global_a_powertrain_volt.dbc": dbc.replace('CM_ "IMPORT _community.dbc";', 'CM_ "IMPORT _community_volt.dbc";'),
  }
