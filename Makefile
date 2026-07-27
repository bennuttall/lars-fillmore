PYTHON := /home/ben/.virtualenvs/lars-analytics/bin/python

all: logs analytics

logs:
	$(PYTHON) process_logs.py

analytics:
	$(PYTHON) build_analytics.py

serve:
	$(PYTHON) -m http.server -d analytics 8000

.PHONY: all logs analytics serve
