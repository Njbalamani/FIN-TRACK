.PHONY: install env migrate run test check lint format schema collectstatic demo-data daily-jobs digests export-data cleanup-preview cleanup docker-up docker-down clean

PYTHON ?= python
PIP ?= $(PYTHON) -m pip
ACCOUNT ?= admin

install:
	$(PIP) install -r requirements.txt

env:
	$(PYTHON) -c "from pathlib import Path; target = Path('.env'); target.write_text(Path('.env.example').read_text()) if not target.exists() else print('.env already exists')"

migrate:
	$(PYTHON) manage.py migrate

run:
	$(PYTHON) manage.py runserver

test:
	$(PYTHON) manage.py test finance

check:
	$(PYTHON) manage.py check
	$(PYTHON) manage.py makemigrations --check --dry-run
	$(PYTHON) manage.py spectacular --file docs/openapi.yaml --validate

lint:
	ruff check accounts finance fintrack_pro manage.py

format:
	ruff format accounts finance fintrack_pro manage.py

schema:
	$(PYTHON) manage.py spectacular --file docs/openapi.yaml --validate

collectstatic:
	$(PYTHON) manage.py collectstatic --noinput

demo-data:
	$(PYTHON) manage.py seed_demo_data --user $(ACCOUNT)

daily-jobs:
	$(PYTHON) manage.py run_daily_jobs

digests:
	$(PYTHON) manage.py send_digests --period week

export-data:
	$(PYTHON) manage.py export_account_data --user $(ACCOUNT) --output export.json

cleanup-preview:
	$(PYTHON) manage.py cleanup_old_data --dry-run

cleanup:
	$(PYTHON) manage.py cleanup_old_data

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

clean:
	$(PYTHON) -c "import pathlib, shutil; [shutil.rmtree(p) for p in pathlib.Path('.').rglob('__pycache__')]; [p.unlink() for p in pathlib.Path('.').rglob('*.pyc')]"
