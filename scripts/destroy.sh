#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 1
sudo containerlab destroy -t topology.clab.yml --cleanup
