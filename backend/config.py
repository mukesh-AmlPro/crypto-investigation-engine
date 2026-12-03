import os


class Settings:
    PROJECT_NAME = "AMLPro Trace"
    VERSION = "0.1.0"
    API_PREFIX = "/api/v1"
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
    DEBUG = ENVIRONMENT == "development"


settings = Settings()
