"""Alembic must run in the container: env.py has to pick the installed sync driver (psycopg2)."""
import io
import os

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_alembic_current_runs_and_reports_head():
    backend_dir = os.path.dirname(os.path.dirname(__file__))
    out = io.StringIO()
    cfg = Config(os.path.join(backend_dir, "alembic.ini"), stdout=out)
    cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
    command.current(cfg)
    # the database sits at the newest migration of the tree (not a hard-coded number: it changes with every migration)
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert f"{head} (head)" in out.getvalue()
