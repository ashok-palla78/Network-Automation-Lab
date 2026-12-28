# Network Automation Lab: BGP/OSPF Routing, Auto-Remediation and Alerting

A virtual network that **detects, explains and repairs its own link failures**. Four FRRouting routers run
**OSPF** and **eBGP** in containers (Containerlab), with **GRE** and **IP-in-IP** tunnels. A Python service
watches the network, exports **Prometheus** metrics, logs the **root cause** of each failure, checks that traffic
rerouted, and **remediates automatically**. **Grafana** dashboards and **Prometheus alert rules** make the
state visible.

**Stack:** Containerlab · FRRouting · OSPF · BGP · GRE · IP-in-IP · Python 3 · Prometheus · Grafana · Docker · Linux

---

## 1. Problem statement
Production networks fail constantly: links flap, routing adjacencies drop, BGP sessions reset. Engineers cannot
repair every event by hand, and a failure that is only noticed by users is already an outage.

This project reproduces the full operations loop on a small multi-protocol network:

> detect -> alert -> find the root cause -> verify traffic rerouted -> remediate -> confirm recovery

**Success criteria:** failures are detected within seconds, end-to-end traffic keeps flowing through the backup
path, the origin of the failure is identified, and the network is restored without human action.

## 2. Solution overview
| Layer | What it does | Tools |
|---|---|---|
| Routing | OSPF (area 0) inside AS 65001, eBGP between AS 65001 and AS 65002, redundant paths | FRRouting |
| Overlay | GRE tunnel r2-r3 and IP-in-IP tunnel r1-r3, built over the OSPF loopbacks | Linux `ip tunnel` |
| Monitoring | Polls OSPF neighbours, BGP sessions, interface state and h1->h2 reachability every 2 s; exposes metrics | Python, `prometheus-client` |
| Root cause | Compares both ends of a failed link, so the origin (admin down) is separated from the symptom (carrier lost) | Python |
| Remediation | After a 15 s hold-down, restores the failed interface; resets a BGP session only if it stays down on healthy links | Python |
| Alerting | `InterfaceDown`, `OSPFNeighborMissing`, `BGPPeerDown`, `EndToEndUnreachable` | Prometheus rules |
| Visualisation | Dashboard "Network Automation Lab" loaded automatically | Grafana |

## 3. Architecture

```
              +--------- r2 ====== eBGP ======+
             /            |                    \
 h1 ---- r1               | OSPF                r4 ---- h2
             \            |                    /
              +--------- r3 ====== eBGP ======+

   AS 65001 (OSPF area 0): r1, r2, r3          AS 65002: r4
   GRE r2<->r3 (172.16.23.0/30)    IP-in-IP r1<->r3 (172.16.13.0/30)
```

| Link | Subnet | Protocol |
|---|---|---|
| r1 - r2 | 10.0.12.0/30 | OSPF |
| r1 - r3 | 10.0.13.0/30 | OSPF |
| r2 - r3 | 10.0.23.0/30 | OSPF |
| r2 - r4 | 10.0.24.0/30 | eBGP |
| r3 - r4 | 10.0.34.0/30 | eBGP |
| h1 - r1 / h2 - r4 | 10.1.1.0/24 / 10.4.4.0/24 | host LANs |

Loopbacks 1.1.1.1 to 4.4.4.4 are used as tunnel endpoints. r2 and r3 originate the h1 LAN into BGP and
redistribute BGP into OSPF, so each side has two paths to the other.

## 4. Getting started

**Prerequisites:** Linux host (Ubuntu 22.04+), Docker, [Containerlab](https://containerlab.dev), Python 3.10+,
`tcpdump`, and the `ip_gre` and `ipip` kernel modules.

```bash
./scripts/deploy.sh            # deploy the lab, wait for convergence, print routing state
./scripts/tunnels.sh           # create the GRE and IP-in-IP tunnels
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python3 netwatch.py            # exporter + auto-remediation (metrics on :8000)
./scripts/start_monitoring.sh  # Prometheus :9090, Grafana :3000 (dashboard loads automatically)
./scripts/destroy.sh           # tear everything down
```

## 5. How it was tested
```bash
./scripts/run_tests.sh         # stop netwatch.py first; runs both tests and writes docs/results.md
```
Or by hand, with `netwatch.py` running:
```bash
./scripts/fail_link.sh r1 eth2     # OSPF reroute
./scripts/fail_link.sh r3 eth3     # BGP failover
```
Method: each test sends 300 pings from h1 to h2, 0.2 s apart, takes down the link that is carrying the traffic
(r1 has two equal-cost paths), and records detection time, packets lost and recovery time from the `netwatch.py` log
(`DETECTED`, `ROOT CAUSE`, `REMEDIATE`, `RECOVERED`, `CONVERGED`).

## 6. Results
| Test | Detection | Packets lost (of 300) | Recovery after detection |
|---|---|---|---|
| r1:eth2 down (OSPF reroute) | 1.7 s | 0 | 18.0 s |
| r3:eth3 down (BGP failover) | 0.7 s | 0 | 18.1 s |

- No ping was lost in either test at the 0.2 s probe resolution, so traffic stayed on the backup path.
- Detection time is bounded by the 2 s polling interval.
- Recovery includes the deliberate **15 s hold-down** before the repair, so the real repair takes about 3 s.

## 7. Root cause and remediation logic
- Both ends of a link go down together. `netwatch.py` compares them: the end that is administratively down is the
  origin, and the end that only lost carrier is a symptom. Only the origin is remediated.
- Remediation waits 15 s, so routing converges first and brief flaps are ignored.
- If a BGP session stays down for 20 s on healthy links, only that session is reset, so the backup path stays up.

## 8. Limitations and future work
- Monitoring polls through `docker exec`, so detection has about 2 s resolution. Streaming telemetry or BFD would be faster.
- Single vendor (FRRouting). A second NOS (for example Nokia SR Linux) would test multi-vendor interoperability.
- Tunnels are static Linux tunnels and are not advertised in the IGP.
- Alerts are visible in Prometheus and Grafana. Alertmanager with a webhook would close the loop.
- Next protocols to add: IS-IS and MPLS (LDP).

## 9. Repository layout
```
topology.clab.yml     lab definition
configs/              FRR configuration per router
scripts/              deploy, tunnels, failure injection, automated tests
netwatch.py           exporter, root-cause logic and remediation
monitoring/           Prometheus config, alert rules, Grafana dashboard
docs/                 screenshots and test results
```

## 10. Screenshots

### Monitoring and alerting
**Grafana dashboard during the failure tests**
![Grafana dashboard during the failure tests](docs/grafana.png)

**Prometheus alerts firing**
![Prometheus alerts firing](docs/alerts.png)

**Prometheus scraping netwatch**
![Prometheus scraping netwatch](docs/prometheus-targets.png)

### Detection, root cause and remediation
**netwatch log**
![Detection, root cause and remediation log](docs/netwatch-log.png)

**Test results**
![Test results](docs/results.png)

### Routing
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

### Tunnels
**GRE packets**
![GRE packets](docs/gre.png)

**IP-in-IP packets**
![IP-in-IP packets](docs/ipip.png)
