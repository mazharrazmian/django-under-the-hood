# Django Under the Hood — Companion Code (Django 6.1 Edition)

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![Django 6.1](https://img.shields.io/badge/Django-6.1-092E20?logo=django&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-43%20passing-2EA44F)
![License: MIT](https://img.shields.io/badge/Code%20License-MIT-blue)

Official companion repository for ***Django Under the Hood: Python Web Development & Framework Internals with Django 6.1 — Deconstructing WSGI, ASGI, the ORM, Migrations, and Async Architecture*** by **Mazhar Ali**.

> **Philosophy — Deconstruct First, Abstract Second:** Every chapter takes a high-level Django 6.1 abstraction, strips it down to pure Python, SQL, or HTTP in [`under_the_hood/`](./under_the_hood), and then applies the production pattern inside the **NexusStore** e-commerce core.

---

## Get the Book

This repository contains the **complete, runnable companion code** (every pure-Python deconstruction script, the full NexusStore Django 6.1 application, deployment configs, and 43 automated tests). The book manuscript is published separately:

- **Amazon Kindle & Paperback:** *(Coming soon — link to be added upon release)*
- **Digital PDF Edition:** *(Coming soon — link to be added upon release)*

Reading on Kindle or print? Clone this repository to run, inspect, and copy every code listing with exact formatting—no manual retyping needed.

---

## Quick Start

**Requirements:** Python **3.12+** (tested on Python 3.13) and Django **6.1+** (tested on Django 6.1.4).

```bash
# 1. Clone the repository
git clone https://github.com/mazharrazmian/django-under-the-hood.git
cd django-under-the-hood

# 2. Create a virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .

# 3. Apply database migrations
python manage.py migrate

# 4. Run the full test suite (all 12 chapters)
python manage.py test

# 5. Start the local development server
python manage.py runserver
```

---

## Chapter-by-Chapter Code Map

Jump straight from any chapter in the book to its standalone pure-Python deconstruction, production Django implementation, and automated tests:

| Ch. | Topic | Pure-Python Deconstruction | NexusStore Implementation | Tests |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Anatomy of a Django Request** (WSGI, ASGI, `HttpRequest`) | [`ch01_raw_wsgi.py`](./under_the_hood/ch01_raw_wsgi.py), [`ch01_raw_asgi.py`](./under_the_hood/ch01_raw_asgi.py) | [`config/wsgi.py`](./config/wsgi.py), [`config/asgi.py`](./config/asgi.py), [`nexus_store/views.py`](./nexus_store/views.py) | [`test_chapters_01_to_05.py`](./tests/test_chapters_01_to_05.py) |
| **2** | **URL Routing & The Middleware Onion** | [`ch02_raw_router.py`](./under_the_hood/ch02_raw_router.py), [`ch02_raw_middleware.py`](./under_the_hood/ch02_raw_middleware.py) | [`catalog/converters.py`](./catalog/converters.py), [`nexus_store/middleware.py`](./nexus_store/middleware.py), [`config/urls.py`](./config/urls.py) | [`test_chapters_01_to_05.py`](./tests/test_chapters_01_to_05.py) |
| **3** | **Function-Based Views & The Decorator Pattern** | [`ch03_raw_decorators.py`](./under_the_hood/ch03_raw_decorators.py) | [`nexus_store/decorators.py`](./nexus_store/decorators.py), [`checkout/services.py`](./checkout/services.py), [`checkout/views.py`](./checkout/views.py) | [`test_chapters_01_to_05.py`](./tests/test_chapters_01_to_05.py) |
| **4** | **Deconstructing Class-Based Views (CBVs & MRO)** | [`ch04_raw_cbv.py`](./under_the_hood/ch04_raw_cbv.py) | [`nexus_store/mixins.py`](./nexus_store/mixins.py), [`catalog/views.py`](./catalog/views.py) | [`test_chapters_01_to_05.py`](./tests/test_chapters_01_to_05.py) |
| **5** | **Models, Metaclasses, Descriptors & Signals** | [`ch05_mini_orm.py`](./under_the_hood/ch05_mini_orm.py), [`ch05_raw_signals.py`](./under_the_hood/ch05_raw_signals.py) | [`catalog/models.py`](./catalog/models.py), [`checkout/models.py`](./checkout/models.py), [`checkout/signals.py`](./checkout/signals.py) | [`test_chapters_01_to_05.py`](./tests/test_chapters_01_to_05.py) |
| **6** | **QuerySets, Lazy Evaluation & SQL Compilation** | [`ch06_lazy_queryset.py`](./under_the_hood/ch06_lazy_queryset.py) | [`catalog/queries.py`](./catalog/queries.py) | [`test_chapter_06.py`](./tests/test_chapter_06.py) |
| **7** | **How Migrations Actually Work** (DAGs, `ProjectState`, Zero-Downtime) | [`ch07_migration_engine.py`](./under_the_hood/ch07_migration_engine.py) | [`0002_product_currency.py`](./catalog/migrations/0002_product_currency.py), [`0003_normalize_currency_codes.py`](./catalog/migrations/0003_normalize_currency_codes.py) | [`test_chapter_07.py`](./tests/test_chapter_07.py) |
| **8** | **Forms, Validation & Data Binding** (`ModelForm`, `FormSet`) | [`ch08_form_engine.py`](./under_the_hood/ch08_form_engine.py) | [`catalog/forms.py`](./catalog/forms.py), [`checkout/forms.py`](./checkout/forms.py), [`checkout/views.py`](./checkout/views.py) | [`test_chapter_08.py`](./tests/test_chapter_08.py) |
| **9** | **The Django Template Engine (DTL) & Native Partials** | [`ch09_template_engine.py`](./under_the_hood/ch09_template_engine.py) | [`nexus_store/context_processors.py`](./nexus_store/context_processors.py), [`catalog_tags.py`](./catalog/templatetags/catalog_tags.py), [`storefront.html`](./templates/catalog/storefront.html) | [`test_chapter_09.py`](./tests/test_chapter_09.py) |
| **10** | **Authentication, Sessions, CSRF & Security Internals** | [`ch10_sessions_and_csrf.py`](./under_the_hood/ch10_sessions_and_csrf.py) | [`nexus_store/auth_backends.py`](./nexus_store/auth_backends.py), [`checkout/views.py`](./checkout/views.py) | [`test_chapter_10.py`](./tests/test_chapter_10.py) |
| **11** | **Async Django & Built-In Background Tasks (`django.tasks`)** | [`ch11_async_adapters_and_tasks.py`](./under_the_hood/ch11_async_adapters_and_tasks.py) | [`checkout/async_views.py`](./checkout/async_views.py), [`checkout/tasks.py`](./checkout/tasks.py) | [`test_chapter_11.py`](./tests/test_chapter_11.py) |
| **12** | **Testing, Caching & Production Deployment** | [`ch12_transactions_and_cache.py`](./under_the_hood/ch12_transactions_and_cache.py) | [`catalog/caching.py`](./catalog/caching.py), [`config/settings_prod.py`](./config/settings_prod.py), [`deploy/`](./deploy) | [`test_chapter_12.py`](./tests/test_chapter_12.py) |

---

## Running Standalone "Under the Hood" Scripts

Every file in [`under_the_hood/`](./under_the_hood) runs independently using the Python standard library (zero Django setup required) and includes self-verifying assertions:

```bash
# Run a single chapter script
python under_the_hood/ch05_mini_orm.py

# Or run all 15 pure-Python deconstruction scripts
for script in under_the_hood/ch*.py; do
  echo "=== Running $script ==="
  python "$script"
done
```

---

## Running Tests & Production Checks

```bash
# Full test suite (43 tests covering Chapters 1–12)
python manage.py test

# Run tests for a specific chapter
python manage.py test tests.test_chapter_06

# Verify Chapter 12 production security settings (0 warnings)
DJANGO_SETTINGS_MODULE=config.settings_prod python manage.py check --deploy
```

---

## Production Deployment Blueprint (Chapter 12)

The [`deploy/`](./deploy) directory provides the container and reverse-proxy topology covered in Chapter 12.5:

- [`deploy/Dockerfile`](./deploy/Dockerfile) — Multi-worker **Gunicorn** supervising async **Uvicorn** ASGI workers (`config.asgi:application`) as a non-root user with `ManifestStaticFilesStorage`.
- [`deploy/nginx.conf`](./deploy/nginx.conf) — **Nginx** reverse proxy serving immutable content-hashed `/static/` assets directly and forwarding `X-Forwarded-Proto` / `X-Forwarded-For` headers to the ASGI upstream.

```bash
docker build -f deploy/Dockerfile -t nexusstore .
docker run -p 8000:8000 \
  -e DJANGO_SECRET_KEY="replace-with-strong-random-key" \
  -e DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1" \
  nexusstore
```

---

## Repository Structure

```text
.
├── pyproject.toml         # PEP 621 project metadata & Django 6.1 dependency
├── manage.py              # Django CLI bootstrap entry point
├── config/                # Settings (dev & prod), root URLs, WSGI & ASGI entry points
├── nexus_store/           # Shared HTTP infrastructure (middleware, decorators, mixins, auth backends)
├── catalog/               # Product catalog app (models, custom converters, QuerySets, forms, caching, tags)
├── checkout/              # Order fulfillment app (CompositePrimaryKey, DB_CASCADE, async views, django.tasks)
├── templates/             # Base layout & Django 6.1 native `{% partialdef %}` storefront components
├── deploy/                # Production Dockerfile (Gunicorn/Uvicorn) & Nginx reverse-proxy config
├── under_the_hood/        # 15 standalone pure-Python deconstructions (Chapters 1–12)
└── tests/                 # 43 automated tests spanning every chapter
```

---

## License

- **Companion Source Code:** Released under the **MIT License** (see [`pyproject.toml`](./pyproject.toml)).
- **Book Manuscript:** Copyright © 2026 **Mazhar Ali**. All rights reserved.
