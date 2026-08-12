.PHONY: up down restart config test validate load incident failure-latency failure-errors failure-saturation recover clean

up:
	docker compose up --build -d

restart:
	docker compose restart

down:
	docker compose down

clean:
	docker compose down -v --remove-orphans

config:
	docker compose config

validate: config
	docker run --rm --entrypoint promtool -v "$(PWD)/prometheus:/etc/prometheus:ro" prom/prometheus:v2.53.0 check config /etc/prometheus/prometheus.yml
	docker run --rm --entrypoint promtool -v "$(PWD)/prometheus:/etc/prometheus:ro" prom/prometheus:v2.53.0 check rules /etc/prometheus/recording-rules.yml /etc/prometheus/slo-rules.yml /etc/prometheus/alerts.yml
	docker run --rm --entrypoint amtool -v "$(PWD)/alertmanager:/etc/alertmanager:ro" prom/alertmanager:v0.27.0 check-config /etc/alertmanager/alertmanager.yml

load:
	docker compose --profile load run --rm k6

test:
	python -m pytest tests -q

incident:
	python scripts/run_incident_drill.py

failure-latency:
	curl -sS -X POST -H 'Content-Type: application/json' -H 'X-Failure-Key: local-lab-only' http://localhost:8000/admin/failure -d '{"mode":"latency","duration_seconds":300,"latency_seconds":1.0}'

failure-errors:
	curl -sS -X POST -H 'Content-Type: application/json' -H 'X-Failure-Key: local-lab-only' http://localhost:8000/admin/failure -d '{"mode":"errors","duration_seconds":300,"error_rate":1.0}'

failure-saturation:
	curl -sS -X POST -H 'Content-Type: application/json' -H 'X-Failure-Key: local-lab-only' http://localhost:8000/admin/failure -d '{"mode":"saturation","duration_seconds":300,"saturation_work_seconds":3.0}'

recover:
	curl -sS -X DELETE -H 'X-Failure-Key: local-lab-only' http://localhost:8000/admin/failure
