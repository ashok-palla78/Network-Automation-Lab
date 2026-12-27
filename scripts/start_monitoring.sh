#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 1
docker rm -f prom grafana 2>/dev/null
docker run -d --name prom --network host \
  -v "$PWD/monitoring/prometheus.yml:/etc/prometheus/prometheus.yml:ro" \
  -v "$PWD/monitoring/alerts.yml:/etc/prometheus/alerts.yml:ro" prom/prometheus
docker run -d --name grafana --network host \
  -v "$PWD/monitoring/grafana/provisioning:/etc/grafana/provisioning:ro" \
  -v "$PWD/monitoring/grafana/dashboards:/var/lib/grafana/dashboards:ro" grafana/grafana
echo "Prometheus: http://localhost:9090   Grafana: http://localhost:3000 (admin/admin)"
echo "The \"Network Automation Lab\" dashboard is loaded automatically."
