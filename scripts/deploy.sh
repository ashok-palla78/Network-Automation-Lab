#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.." || exit 1
sudo modprobe -a ip_gre ipip || true
sudo containerlab deploy -t topology.clab.yml --reconfigure
echo "Waiting 20s for OSPF/BGP to converge..."; sleep 20
./scripts/verify.sh
