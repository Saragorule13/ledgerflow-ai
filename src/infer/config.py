from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "local"
    app_name: str = "infer"
    api_key: str | None = None
    # Privacy / data lifecycle. Balanced enables SIE privacy models on minimized
    # text; strict disables optional SIE enrichments; off is the demo escape hatch.
    privacy_mode: str = "balanced"
    privacy_master_key: str | None = None
    privacy_key_version: str = "v1"
    privacy_encryption_enabled: bool = False
    privacy_media_retention_days: int = 30
    privacy_message_retention_days: int = 180
    privacy_audit_retention_days: int = 2555
    privacy_dlp_enabled: bool = True
    privacy_redact_logs: bool = True
    dashboard_username: str = "operator"
    dashboard_password: str | None = None
    trusted_hosts: str = "localhost,127.0.0.1,testserver"
    api_docs_enabled: bool = False
    # Unlocks the dashboard demo routes (WhatsApp Simulator chat, archive demo
    # runs) outside APP_ENV=local. The API key check still applies.
    demo_endpoints_enabled: bool = False
    # Demo-only GSTR-2B bypass for valid new supplier GSTINs. Default false;
    # only effective in local/development/demo/test environments.
    demo_allow_new_suppliers: bool = False
    # Generate the TallyPrime voucher automatically when an invoice is approved.
    tally_auto_export: bool = False
    # Zoho Books OAuth (optional integration). Data center determines the
    # accounts and API base URLs; only the allowlisted values are accepted.
    zoho_client_id: str | None = None
    zoho_client_secret: str | None = None
    zoho_redirect_uri: str | None = None
    zoho_data_center: str = "in"
    # Explicit local/demo escape hatch for synthetic GST data. Never enable in
    # production: live Zoho organisations should have GST configured normally.
    zoho_demo_mode: bool = False
    frontend_url: str = "http://localhost:3000"
    database_url: str = "postgresql://infer:infer_dev@localhost:5432/infer"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    whatsapp_verify_token: str | None = None
    whatsapp_app_secret: str | None = None
    whatsapp_access_token: str | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_graph_api_version: str = "v24.0"
    whatsapp_auto_process: bool = False
    whatsapp_send_enabled: bool = False
    whatsapp_provider: str = "meta"
    # Comma-separated owner numbers allowed to change TallyPrime settings over
    # WhatsApp. Empty means nobody can; vendors must never edit the ledger mapping.
    whatsapp_admin_numbers: str = ""
    # Optional inbound allowlist for a local/demo number. Empty allows all senders.
    whatsapp_allowed_numbers: str = ""
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_whatsapp_from: str | None = None
    twilio_webhook_url: str | None = None
    twilio_content_sid: str | None = None
    twilio_template_variables: bool = False
    # Evolution API relays the official WhatsApp Cloud API. Set
    # WHATSAPP_PROVIDER=evolution to use it instead of talking to Meta directly.
    evolution_base_url: str = "http://localhost:8080"
    evolution_api_key: str | None = None
    evolution_instance: str = "ledgerflow"
    evolution_webhook_secret: str | None = None
    # WAHA is the unofficial fallback (WhatsApp Web protocol). Demo only.
    waha_base_url: str = "http://localhost:3000"
    waha_api_key: str | None = None
    waha_session: str = "default"
    waha_webhook_secret: str | None = None
    # Demo-only: replace text approval instructions with a WAHA poll.
    waha_demo_polls: bool = False
    email_send_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    email_from: str | None = None
    smtp_use_tls: bool = True

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
