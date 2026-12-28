from __future__ import annotations

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Override via the GITHUB_REPO env var (see .env.example) to point at your own
    # fork of the pocket-nutrition/knowledge repository.
    github_repo: str = "pocket-nutrition/knowledge"
    # Optional: a public repository can be read without a token. Only needed to raise the
    # GitHub API rate limit.
    github_token: str = ""
    redis_url: str = "redis://redis:6379/2"
    # No default on purpose: when unset, POST /admin/reload is disabled.
    reload_token: str = ""
    database_url: str | None = None
    api_url: str = "https://api.pocketnutrition.org"
    # Reports and votes need a Vault account. `vault_url` is the vault's public address: this service calls it,
    # and names it to the API, which must list its host in PN_TRUSTED_VAULTS. `me_url` is the vault viewer,
    # where people log in; its DATASET_URL must be the address of this site.
    vault_url: str = "https://vault.pocketnutrition.org"
    me_url: str = "https://me.pocketnutrition.org"
    # How long a sign-in lasts here. The vault's token ends after an hour (VAULT_CONTRIBUTOR_TOKEN_TTL_S).
    contributor_session_s: int = 3600

    class Config:
        env_file = ".env"


settings = Settings()
