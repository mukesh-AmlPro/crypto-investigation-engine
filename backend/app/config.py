import os


class Settings:
    PROJECT_NAME = "AMLPro Crypto Investigator"
    VERSION = "0.9.0"
    API_PREFIX = "/api/v1"
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
    DEBUG = ENVIRONMENT == "development"


settings = Settings()
