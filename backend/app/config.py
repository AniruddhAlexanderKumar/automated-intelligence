import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql+psycopg://automated:automated@localhost:5432/automated"
    secret_key: str = "dev-only-insecure-secret-change-me"
    public_url: str = "http://localhost:8000"
    cors_origins: str = ""

    storage_backend: str = "local"  # local | s3
    storage_path: str = "./data/storage"
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    s3_region: str = "ap-south-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""

    email_backend: str = "console"  # console | smtp
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = "no-reply@example.com"
    require_email_verification: bool = True

    session_hours: int = 24
    link_ttl_seconds: int = 300

    max_file_mb: int = 15
    max_pages: int = 20
    max_batch_files: int = 200
    job_timeout_seconds: int = 300
    job_max_attempts: int = 3
    worker_max_rss_mb: int = 2500
    ocr_render_scale: float = 1.4

    clamav_host: str = ""
    clamav_port: int = 3310
    require_malware_scan: bool = False

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    plans_file: str = str(ROOT / "config" / "plans.yaml")
    frontend_dist: str = str(ROOT / "frontend" / "dist")

    def check(self) -> None:
        if self.environment == "production":
            if self.secret_key.startswith("dev-only") or len(self.secret_key) < 32:
                raise RuntimeError("SECRET_KEY must be a random value of 32+ characters in production")
            if self.email_backend == "console":
                raise RuntimeError("EMAIL_BACKEND=smtp is required in production")
        if self.razorpay_key_id and not self.razorpay_key_id.startswith("rzp_test_"):
            raise RuntimeError("Only Razorpay TEST keys are accepted; live payments are disabled")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.check()
    return s


@lru_cache
def get_plans() -> dict:
    with open(get_settings().plans_file) as fh:
        return yaml.safe_load(fh)["plans"]


def razorpay_plan_id(plan: str) -> str:
    env = get_plans()[plan].get("razorpay_plan_env", "")
    return os.environ.get(env, "") if env else ""
