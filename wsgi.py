"""Entry point WSGI untuk PythonAnywhere dan server WSGI lain.

PythonAnywhere tidak menjalankan file ini secara langsung. File WSGI yang
dieksekusi ada di /var/www/<username>_pythonanywhere_com_wsgi.py. Salin isi
file ini ke sana, atau tambahkan root proyek ke sys.path lalu impor
``application`` dari file ini.

Contoh isi file WSGI PythonAnywhere:

    import sys

    project_home = "/home/<username>/BISA"
    if project_home not in sys.path:
        sys.path.insert(0, project_home)

    from wsgi import application  # noqa: E402,F401

Untuk server WSGI lain (misalnya gunicorn di VPS):

    gunicorn wsgi:application
"""

import os

from app import create_app

# Factory app ada di app/__init__.py; run.py juga memakai factory yang sama.
application = create_app()

# Samakan perilaku dengan run.py: muat model lebih awal agar request analisis
# pertama tidak menunggu impor scikit-learn. Matikan dengan WARMUP_MODEL=0 bila
# startup worker terasa terlalu lama.
if os.getenv("WARMUP_MODEL", "1").strip().lower() in {"1", "true", "yes"}:
    from app.ai.engine import engine_status

    engine_status()
