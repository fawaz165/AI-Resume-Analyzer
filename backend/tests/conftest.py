import pytest

from app.routes.resumes import reset_analysis_cache
from app.services.job_matcher import reset_embedding_model_cache
from app.utils.rate_limit import reset_rate_limits


@pytest.fixture(autouse=True)
def isolated_test_database(tmp_path_factory, monkeypatch):
    """Isolate every test onto its own temporary SQLite file instead of backend/data/resumeai.db."""
    db_dir = tmp_path_factory.mktemp("resumeai_db")
    db_file = db_dir / "test_resumeai.db"
    monkeypatch.setenv("RESUMEAI_DB_PATH", str(db_file))
    reset_analysis_cache()
    reset_embedding_model_cache()
    reset_rate_limits()
    yield db_file
    reset_analysis_cache()
    reset_embedding_model_cache()
    reset_rate_limits()
