# Network Automation Lab: BGP/OSPF Routing, Auto-Remediation and Alerting

A virtual network built with [Containerlab](https://containerlab.dev) and [FRRouting](https://frrouting.org).
Four routers run **OSPF** inside AS 65001 and **eBGP** to AS 65002. **GRE** and **IP-in-IP** tunnels run
over the OSPF loopbacks. A Python service monitors the network, exports **Prometheus** metrics, logs a
root cause when a link fails, and **remediates** automatically. **Grafana** dashboards and **Prometheus
alert rules** sit on top.

## Problem
Network events (a failed link, a lost routing adjacency) must be detected, understood and fixed quickly,
without waiting for a person. This lab reproduces that loop on a small multi-protocol network:
detect -> alert -> find the root cause -> verify traffic rerouted -> remediate -> confirm recovery.

## Topology
```
 h1 -- r1 ---------- r2 ===(eBGP)=== r4 -- h2
        \           /  \             /
         \         /    \           /
          +-- r3 -+      +--(eBGP)--+
                 \______________/
   AS 65001 (OSPF area 0): r1, r2, r3      AS 65002: r4
   GRE r2<->r3 (172.16.23.0/30)   IP-in-IP r1<->r3 (172.16.13.0/30)
```
(r1-r2, r1-r3, r2-r3 are the OSPF triangle; r2-r4 and r3-r4 are the two eBGP links.)

## Stack
Containerlab, FRRouting (OSPF, BGP), Linux GRE/IP-in-IP, Python 3, Prometheus, Grafana, Docker.

## Quick start
```bash
./scripts/deploy.sh            # deploy lab, wait for convergence, print state
./scripts/tunnels.sh           # create GRE + IP-in-IP tunnels
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python3 netwatch.py            # exporter + auto-remediation (metrics on :8000)
./scripts/start_monitoring.sh  # Prometheus :9090, Grafana :3000
```

The Grafana dashboard ("Network Automation Lab") is loaded automatically.

## Failure tests
```bash
./scripts/run_tests.sh              # stop netwatch.py first; runs both tests and writes docs/results.md
```
Or by hand, with `netwatch.py` running:
```bash
./scripts/fail_link.sh r1 eth1      # OSPF reroutes via r3
./scripts/fail_link.sh r2 eth3      # BGP fails over to r3
```
The automated test breaks the link that is carrying the h1 to h2 traffic, because r1 has two equal-cost paths.
`netwatch.py` logs `DETECTED`, `ROOT CAUSE`, `REMEDIATE`, `RECOVERED` and `CONVERGED` lines, and the
Prometheus rules fire `InterfaceDown`, `OSPFNeighborMissing`, `BGPPeerDown`.

## Root cause and remediation logic
- Both ends of a link go down together. `netwatch.py` compares them: the end that is administratively down is
  the origin, the end that only lost carrier is a symptom. Only the origin is remediated.
- Remediation waits 15 s so that routing converges first and brief flaps are ignored.
- If a BGP session stays down for 20 s on healthy links, only that session is reset, so the backup path stays up.

## Results (measured on my run)
| Test | Detection | Packets lost (x 0.2 s) | Recovery after detection |
|---|---|---|---|
| r1:eth2 down (OSPF reroute) | 1.7 s | 0 | 18.0s |
| r3:eth3 down (BGP failover) | 0.7 s | 0 | 18.1s |

Each test sent 300 pings, 0.2 s apart. Detection depends on the 2 s polling interval. Recovery includes a deliberate 15 s hold-down before the repair.


## Repo layout
`topology.clab.yml` lab definition - `configs/` FRR configs - `scripts/` deploy, tunnels, failure tests -
`netwatch.py` exporter and remediation - `monitoring/` Prometheus config, alert rules and Grafana dashboard.

## Screenshots

**Grafana dashboard during the failure tests**

![Grafana dashboard during the failure tests](docs/grafana.png)

**Prometheus alerts firing**

![Prometheus alerts firing](docs/alerts.png)

**Prometheus scraping netwatch**

![Prometheus scraping netwatch](docs/prometheus-targets.png)

**Detection, root cause and remediation log**

![Detection, root cause and remediation log](docs/netwatch-log.png)

**Test results**

![Test results](docs/results.png)

**Lab containers**

![Lab containers](docs/containerlab.png)

**OSPF neighbours on r1**

![OSPF neighbours on r1](docs/ospf.png)

**BGP sessions on r4**

![BGP sessions on r4](docs/bgp.png)

**r1 routes before the failure (two paths)**

![r1 routes before the failure (two paths)](docs/routes.png)

**r1 routes during the failure (one path)**

![r1 routes during the failure (one path)](docs/reroute.png)

**GRE packets**

![GRE packets](docs/gre.png)

**IP-in-IP packets**

![IP-in-IP packets](docs/ipip.png)
