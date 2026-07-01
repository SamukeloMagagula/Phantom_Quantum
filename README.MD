# Raspberry Pi k3s Cluster — Design 

## 1. Goal

Turn 5 Raspberry Pis into a managed cluster where:

- 4 Pis form a lightweight Kubernetes (**k3s**) cluster running an existing full-stack
  web application with high availability.
- Traffic is load-balanced across app replicas and exposed on the LAN/WAN.
- A single dashboard monitors the health of **all 5** Pis.
- The 5th Pi runs **Kali Linux standalone** (outside the cluster) as an attacker/auditor.
  Its tooling and audit app are deferred to a later sub-project; it is only included in
  monitoring here.

## 2. Decomposition (full effort)

This overall effort breaks into independent sub-projects, built in order:

1. **Base cluster + app + monitoring** ← *this spec*
2. Kali node bring-up (standalone Kali install, network placement)
3. Security-audit application (existing scanner vs. custom app — undecided)

Each subsequent sub-project gets its own spec → plan → implementation cycle.

## 3. Topology

| Pi | Hostname (proposed) | Role |
|----|--------------------|------|
| Pi A | `pi-cp` | k3s **server** (control-plane); Monitoring; Load Balancer; **MariaDB** (single instance on SSD); local container registry |
| Pi B | `pi-w1` | k3s **agent** (worker) — app replica |
| Pi C | `pi-w2` | k3s **agent** (worker) — WebSecurityAuditor |
| Pi D | `pi-w3` | k3s **agent** (worker) — app replica |
| Pi E | `pi-kali` | **Standalone Kali** (not a k3s node); monitored via node-exporter only |

**Hardware baseline:** Raspberry Pi 4/5, 4GB+ RAM each, each with an SSD/USB drive.
The DB and monitoring load lives on Pi A, which must have its SSD for MariaDB durability.

## 4. Architecture & Components

### 4.1 Operating system & prerequisites (all 4 cluster Pis)
- **Raspberry Pi OS Lite (64-bit / arm64)**.
- **Static IPs** on the home LAN (reserved range documented in the plan).
- SSH key-based access; password login disabled.
- Kernel cgroups enabled (`cgroup_memory=1 cgroup_enable=memory` in `cmdline.txt`) —
  required for k3s.
- SSD/USB drive mounted for persistent data on Pi A.

### 4.2 k3s cluster
- Pi A installed as the k3s **server**; Pis B/C/D join as **agents** using the node token.
- k3s ships with Traefik (ingress) and a service load balancer; we replace/augment the
  L2 LB with **MetalLB** to hand out a real LAN IP for the app's ingress.

### 4.3 Application tier (existing Python + MariaDB app)
- **Not yet containerized.** Write an **arm64 Dockerfile** for the Python backend (and a
  separate image for the frontend if it is a separate SPA; TBD at implementation from the
  actual repo).
- Images pushed to a **local container registry** on Pi A (avoids external registry and
  keeps pulls on-LAN and fast).
- Deployed as a **Deployment with 3 replicas** + a `Service`; k8s spreads replicas across
  the 3 workers (pod anti-affinity to encourage one-per-node).
- App configuration (DB host, credentials) via `ConfigMap` + `Secret`.

### 4.4 Database tier (MariaDB)
- **Single MariaDB instance** on Pi A, backed by a `PersistentVolume` on Pi A's SSD
  (local-path or an explicit hostPath PV pinned to Pi A).
- Not replicated in this sub-project (single-writer is acceptable for a homelab; HA DB is
  a future enhancement, not YAGNI now).
- Scheduled logical backups (`mysqldump`) to the SSD; retention documented in the plan.
- Exposed only inside the cluster via a `Service` (no LAN/public exposure).

### 4.5 Load balancing & ingress
- **MetalLB** (L2 mode) provides an external LAN IP from a reserved address pool.
- **Traefik** ingress routes that IP to the app `Service`, spreading requests across the
  3 replicas. This is the concrete realization of the original "load balancer" Pi.

### 4.6 Monitoring / dashboard (all 5 Pis)
- **Built by us** run on Pi A.
- **node-exporter** on every Pi — including **Pi E (Kali)**, which is scraped as an
  external target even though it is not a k3s node.
- Prometheus also scrapes k3s/kubelet and pod metrics.
- Grafana dashboards: per-node health (CPU/mem/disk/net) for all 5 boxes + app/cluster
  overview. This is the concrete realization of the original "dashboard monitoring all 5."

## 5. Data flow

1. Client on LAN hits the MetalLB LAN IP.
2. Traefik ingress terminates and routes to the app `Service`.
3. `Service` load-balances across the 3 Python app replicas on workers B/C/D.
4. App replicas connect to the MariaDB `Service` (Pi A) for reads/writes.
5. Prometheus (Pi A) scrapes node-exporter on all 5 Pis + cluster metrics; Grafana renders.

## 6. Original request → this design (mapping)

| Original ask | Realized as |
|--------------|-------------|
| "behave like a cluster" | k3s across Pis A–D |
| "load balancer Pi" | MetalLB + Traefik ingress (on Pi A) |
| "dashboard monitoring all 5" | node-exporter on every Pi |
| "full-stack web app Pi" | Python + MariaDB app, 3 replicas across workers |
| "Kali + security audit app Pi" | Pi E standalone — **deferred to later sub-project** |

## 7. Error handling & resilience

- **Worker failure:** k3s reschedules app pods onto surviving workers; app stays up
  (degraded replica count). MetalLB/Traefik drop the dead endpoint.
- **Control-plane (Pi A) failure:** single point of failure in this sub-project — app
  pods keep running but scheduling, ingress, DB, and monitoring go down. Accepted
  trade-off for a 4-node homelab; HA control-plane is a documented future enhancement.
- **DB failure/corruption:** restore from the latest `mysqldump` on the SSD.
- **SD/SSD wear:** DB writes land on the SSD, not the SD card.

## 8. Testing / validation

- **Cluster:** `kubectl get nodes` shows 4 Ready nodes; taints/labels correct.
- **App:** curling the MetalLB IP returns the app; scaling replicas up/down works;
  killing a worker's pod reschedules it.
- **LB:** repeated requests hit different replicas (verify via pod hostname/logs).
- **DB:** app reads/writes persist; pod restart retains data; backup + restore rehearsed.
- **Monitoring:** Grafana shows all 5 nodes reporting, including Pi E.

## 9. Out of scope (this sub-project)

- Kali install and pentest tooling on Pi E.
- The security-audit application (existing scanner vs. custom — undecided).
- Public/internet exposure, TLS certs from a public CA, external DNS.
- HA control-plane and DB replication.

## 10. Inputs needed at implementation start

- Location of the existing app's code (local path or Git URL).
- Whether the frontend is a separate SPA (own image) or Python serves the HTML.
- Confirmed static IP assignments / reserved LAN range and the MetalLB pool.

## 11. Assumptions

- Pis are on the user's home LAN; access is **LAN-only** for now (no internet exposure).
- User can assign static IPs / DHCP reservations on their router.
- 64-bit OS on all cluster Pis (required for arm64 images + modern k3s).
