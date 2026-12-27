#!/usr/bin/env bash
[ $# -eq 2 ] || { echo "usage: $0 <router> <iface>"; exit 1; }
echo "RESTORED $(date +%H:%M:%S.%N) $1:$2"
docker exec clab-netlab-"$1" ip link set "$2" up
