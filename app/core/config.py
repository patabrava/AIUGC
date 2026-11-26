"""
Lippe Lift Studio Configuration Module
Loads and validates environment variables using Pydantic Settings.
Per Constitution § III: Deterministic Execution
"""

import hashlib
import math
import os
import tempfile
from decimal import Decimal
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AliasChoices, Field, field_validator, model_validator
from typing import Any, Literal, Optional


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        populate_by_name=True,
        extra="ignore"
    )

    def __init__(self, **values: Any):
        values.setdefault("_env_file", os.getenv("APP_ENV_FILE", ".env"))
        super().__init__(**values)
    
    # Application
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    
    # Supabase
    supabase_url: str = Field("", description="Supabase project URL")
    supabase_key: str = Field(
        "",
        validation_alias=AliasChoices("SUPABASE_KEY", "SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY"),
        description="Supabase anon key or service role key",
    )
    supabase_service_key: str = Field(
        "",
        validation_alias=AliasChoices("SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY"),
        description="Supabase service role key",
    )
    
    # LLM Providers
    openai_api_key: str = Field("", description="OpenAI API key (required for Sora video generation)")
    openai_model: str = Field("gpt-4o-mini", description="Default OpenAI model identifier")
    magnific_api_key: str = Field(
        "",
        validation_alias=AliasChoices("MAGNIFIC_API_KEY"),
        description="Magnific API key for actor LoRA training and scene reference generation",
    )
    magnific_base_url: str = Field(
        "https://api.magnific.com/v1",
        validation_alias=AliasChoices("MAGNIFIC_BASE_URL"),
        description="Base URL for Magnific API calls",
    )
    gemini_provider: Literal["vertex", "gemini_api"] = Field(
        "vertex",
        validation_alias=AliasChoices("GEMINI_PROVIDER"),
        description="Primary Gemini transport. Use Vertex by default; gemini_api is legacy fallback only.",
    )
    gemini_api_fallback_enabled: bool = Field(
        False,
        validation_alias=AliasChoices("GEMINI_API_FALLBACK_ENABLED"),
        description="Allow the consumer Gemini API key path for explicitly unsupported Vertex features.",
    )
    gemini_deep_research_provider: Literal["vertex_grounded", "gemini_api"] = Field(
        "vertex_grounded",
        validation_alias=AliasChoices("GEMINI_DEEP_RESEARCH_PROVIDER"),
        description="Research transport. vertex_grounded uses Vertex Gemini with Google Search grounding.",
    )
    gemini_api_key: str = Field(
        "",
        validation_alias=AliasChoices("gemini_api_key", "GEMINI_API_KEY"),
        description="Legacy Gemini API key. Only used when GEMINI_API_FALLBACK_ENABLED=true.",
    )
    gemini_topic_model: str = Field("gemini-2.5-flash", description="Legacy Gemini API model for fallback topic generation")
    gemini_image_model: str = Field(
        "gemini-2.5-flash-image",
        description="Legacy Gemini API image model for fallback blog previews",
    )
    gemini_deep_research_agent: str = Field(
        "deep-research-preview-04-2026",
        description="Legacy Gemini Interactions API agent for Deep Research fallback",
    )
    vertex_gemini_model: str = Field(
        "gemini-2.5-flash",
        validation_alias=AliasChoices("VERTEX_GEMINI_MODEL"),
        description="Vertex Gemini model for text and JSON generation",
    )
    vertex_gemini_location: str = Field(
        "",
        validation_alias=AliasChoices("VERTEX_GEMINI_LOCATION"),
        description="Optional text/JSON region override; blank uses the Vertex video region.",
    )
    vertex_gemini_image_model: str = Field(
        "gemini-2.5-flash-image",
        validation_alias=AliasChoices("VERTEX_GEMINI_IMAGE_MODEL"),
        description="Vertex Gemini image generation model",
    )
    vertex_gemini_image_location: str = Field(
        "global",
        validation_alias=AliasChoices("VERTEX_GEMINI_IMAGE_LOCATION"),
        description="Vertex location for Gemini image generation requests",
    )
    vertex_grounded_research_model: str = Field(
        "gemini-2.5-pro",
        validation_alias=AliasChoices("VERTEX_GROUNDED_RESEARCH_MODEL"),
        description="Vertex Gemini model used for grounded research replacement",
    )
    vertex_grounded_research_location: str = Field(
        "global",
        validation_alias=AliasChoices("VERTEX_GROUNDED_RESEARCH_LOCATION"),
        description="Vertex location for grounded Search requests.",
    )
    gemini_topic_timeout_seconds: int = Field(
        600,
        ge=30,
        le=1800,
        description="Maximum time to wait for Gemini topic requests",
    )
    gemini_topic_poll_seconds: int = Field(
        5,
        ge=1,
        le=30,
        description="Polling interval for Gemini Deep Research interactions",
    )
    magnific_api_key: str = Field(
        "",
        validation_alias=AliasChoices("MAGNIFIC_API_KEY"),
        description="Magnific API key for ActorIdentity LoRA and Mystic still generation",
    )
    magnific_base_url: str = Field(
        "https://api.magnific.com",
        validation_alias=AliasChoices("MAGNIFIC_BASE_URL"),
    )
    magnific_timeout_seconds: int = Field(
        60,
        ge=5,
        le=300,
        validation_alias=AliasChoices("MAGNIFIC_TIMEOUT_SECONDS"),
    )
    magnific_poll_seconds: int = Field(
        10,
        ge=2,
        le=60,
        validation_alias=AliasChoices("MAGNIFIC_POLL_SECONDS"),
    )
    magnific_webhook_secret: str = Field(
        "",
        validation_alias=AliasChoices("MAGNIFIC_WEBHOOK_SECRET"),
    )
    scene_reference_style_loras: str = Field(
        (
            "bathroom_accessibility_a=bathroom-accessibility-a:65,"
            "car_transfer_residential_a=car-transfer-residential-a:65,"
            "home_living_room_advice_a=home-living-room-advice-a:65"
        ),
        validation_alias=AliasChoices("SCENE_REFERENCE_STYLE_LORAS"),
        description=(
            "Comma-separated scene style LoRAs for Magnific Mystic, e.g. "
            "bathroom_accessibility_a=bathroom-accessibility-a:65"
        ),
    )
    actor_identity_gate_mode: Literal["manual", "disabled"] = Field(
        "manual",
        validation_alias=AliasChoices("ACTOR_IDENTITY_GATE_MODE"),
    )
    
    # Video Providers
    google_ai_project_id: Optional[str] = Field(None, description="Google Cloud project ID")
    google_application_credentials: str = Field(
        "",
        description="Optional explicit path to Google Application Default Credentials JSON",
    )
    google_application_credentials_json: str = Field(
        "",
        validation_alias=AliasChoices("GOOGLE_APPLICATION_CREDENTIALS_JSON"),
        description="Optional raw ADC JSON for environments that inject credentials as a secret value",
    )
    vertex_ai_project_id: str = Field("", description="Google Cloud project ID for Vertex AI video generation")
    vertex_ai_location: str = Field("us-central1", description="Vertex AI region for video generation")
    vertex_ai_enabled: bool = Field(default=False, description="Enable the explicit Vertex AI provider path")
    vertex_ai_output_gcs_uri: str = Field(
        "",
        description="Optional GCS URI prefix for Vertex AI video outputs",
    )
    deepgram_api_key: str = Field("", description="Deepgram API key for speech-to-text captioning")
    # sora_api_key: str = Field(default="", description="Sora 2 API key")  # Future
    
    # Video Storage
    cloudflare_r2_account_id: str = Field("", description="Cloudflare account ID for R2")
    cloudflare_r2_access_key_id: str = Field("", description="Cloudflare R2 access key ID")
    cloudflare_r2_secret_access_key: str = Field("", description="Cloudflare R2 secret access key")
    cloudflare_r2_bucket_name: str = Field("", description="Cloudflare R2 bucket name")
    cloudflare_r2_public_base_url: str = Field("", description="Public base URL for Cloudflare R2 objects")
    cloudflare_r2_region: str = Field("auto", description="Cloudflare R2 region name")
    cloudflare_r2_endpoint_url: Optional[str] = Field(
        default=None,
        description="Optional explicit Cloudflare R2 S3 endpoint URL",
    )
    cloudflare_r2_video_prefix: str = Field(
        default="Lippe Lift Studio/videos",
        description="Object key prefix for generated videos in Cloudflare R2",
    )
    cloudflare_r2_image_prefix: str = Field(
        default="Lippe Lift Studio/images",
        description="Object key prefix for generated images in Cloudflare R2",
    )
    use_url_based_upload: bool = Field(
        default=False,
        description="Enable source URL ingestion before storing videos in Cloudflare R2"
    )
    video_poller_enable_script_bank_expansion: bool = Field(
        default=False,
        description="Enable the daily topic script-bank expansion inside the video poller worker",
    )
    seo_topic_catalog_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("SEO_TOPIC_CATALOG_ENABLED"),
        description="Enable the guarded SEO opportunity catalog for topic research and blog generation.",
    )
    video_poller_identity: str = Field(
        default="",
        description="Optional stable identity label for the video poller worker instance",
    )
    veo_daily_generation_limit: int = Field(
        default=10,
        ge=1,
        description="Maximum Veo generations allowed per Pacific day for this project ledger",
    )
    veo_minute_generation_limit: int = Field(
        default=2,
        ge=1,
        description="Maximum Veo generations allowed per UTC minute for this project ledger",
    )
    veo_quota_soft_buffer: int = Field(
        default=0,
        ge=0,
        description="Optional safety buffer subtracted from the configured Veo daily limit",
    )
    veo_enable_efficient_long_route: bool = Field(
        default=True,
        description="Use the 8s-base long-route profile by default for the 16s and 32s Veo tiers; disable to fall back to legacy 4s-base 32s routing",
    )
    veo_quota_freeze_on_unexpected_429: bool = Field(
        default=True,
        description="Freeze further Veo submits until next Pacific reset after an unexpected provider 429",
    )
    veo_disable_local_quota_guard: bool = Field(
        default=False,
        description="Bypass local Veo quota freezes and ledger checks for development multi-key testing",
    )
    veo_disable_all_quota_controls: bool = Field(
        default=False,
        description="Bypass all Veo quota guards, freezes, and reservations for controlled testing",
    )
    veo_use_reference_images: bool = Field(
        default=False,
        validation_alias=AliasChoices("VEO_USE_REFERENCE_IMAGES"),
        description="Attach global Veo subject reference images to base video submissions",
    )
    veo_enable_segmented_route: bool = Field(
        default=False,
        validation_alias=AliasChoices("VEO_ENABLE_SEGMENTED_ROUTE"),
        description=(
            "Route 16s+ Character-Consistency videos through independent 8s reference-anchored "
            "segments stitched with ffmpeg instead of Veo extend-chaining. Eliminates cross-hop "
            "character drift by re-attaching the actor reference bundle to every segment."
        ),
    )
    veo_reference_image_paths: str = Field(
        default=(
            "static/images/video-references/front.png,"
            "static/images/video-references/profile.png,"
            "static/images/video-references/full-body.png"
        ),
        validation_alias=AliasChoices("VEO_REFERENCE_IMAGE_PATHS"),
        description="Comma-separated local paths for up to three Veo subject reference images",
    )
    veo_quota_project_scope: str = Field(
        default="default-gemini-project",
        description="Operator label for the Google project whose Veo quota is being guarded",
    )
    semantic_ugc_veo_price_per_provider_second_usd: Decimal = Field(
        default=Decimal("0.40"),
        gt=0,
        validation_alias=AliasChoices("SEMANTIC_UGC_VEO_PRICE_PER_PROVIDER_SECOND_USD"),
        description="Trusted Veo price per provider second for Semantic UGC approvals",
    )
    semantic_scene_plate_model: str = Field(
        default="gemini-nano-banana-2.1",
        validation_alias=AliasChoices("SEMANTIC_SCENE_PLATE_MODEL"),
        min_length=1,
        description="Stable Gemini image model used only for Semantic UGC scene plates.",
    )
    semantic_scene_plate_image_size: Literal["2K", "4K"] = Field(
        default="2K",
        validation_alias=AliasChoices("SEMANTIC_SCENE_PLATE_IMAGE_SIZE"),
    )
    semantic_scene_plate_contract_version: str = Field(
        default="flash-photographic-integration-v15",
        validation_alias=AliasChoices("SEMANTIC_SCENE_PLATE_CONTRACT_VERSION"),
        min_length=1,
    )
    semantic_scene_identity_gate_model: str = Field(
        default="gemini-2.5-flash",
        validation_alias=AliasChoices("SEMANTIC_SCENE_IDENTITY_GATE_MODEL"),
        min_length=1,
        description="Current stable multimodal Gemini model used for scene and final-video identity QA.",
    )
    semantic_scene_identity_gate_location: str = Field(
        default="global",
        validation_alias=AliasChoices("SEMANTIC_SCENE_IDENTITY_GATE_LOCATION"),
        min_length=1,
        description="Vertex location used for low-latency scene-plate identity checks.",
    )
    semantic_scene_identity_min_confidence: float = Field(
        default=0.90,
        validation_alias=AliasChoices("SEMANTIC_SCENE_IDENTITY_MIN_CONFIDENCE"),
        ge=0.0,
        le=1.0,
    )
    semantic_video_identity_min_confidence: float = Field(
        default=0.90,
        validation_alias=AliasChoices("SEMANTIC_VIDEO_IDENTITY_MIN_CONFIDENCE"),
        ge=0.0,
        le=1.0,
    )

    # New evaluations use BytePlus directly; historical rows keep their persisted host.
    seedance_evaluation_provider: Literal["modelark", "runway"] = "modelark"
    modelark_api_key: str = Field("", repr=False, validation_alias=AliasChoices("MODELARK_API_KEY", "ARK_API_KEY"))
    modelark_api_base_url: str = "https://ark.ap-southeast.bytepluses.com/api/v3"
    modelark_api_timeout_seconds: float = Field(30, gt=0, le=120)
    modelark_evaluation_enabled: bool = False
    modelark_evaluation_operator_emails: str = ""
    modelark_evaluation_allowed_resolutions: str = "480p,720p"
    modelark_usd_per_million_tokens: Decimal = Field(Decimal("10.70"), gt=0)
    # Quota/admission units are integer USD microdollars, not Runway credits.
    modelark_evaluation_max_credits_per_run: int = Field(2_000_000, ge=1)
    modelark_evaluation_daily_credit_limit: int = Field(10_000_000, ge=1)
    modelark_evaluation_max_active: int = Field(1, ge=1, le=5)
    modelark_evaluation_min_submit_interval_seconds: int = Field(30, ge=0)
    modelark_poll_interval_seconds: int = Field(10, ge=5)
    modelark_poll_max_age_seconds: int = Field(7200, ge=300)
    modelark_output_allowed_hosts: str = "ark-content-generation-ap-southeast-1.tos-ap-southeast-1.volces.com"
    modelark_output_max_bytes: int = Field(150 * 1024 * 1024, ge=1024)
    modelark_output_download_timeout_seconds: float = Field(180, gt=0)
    # Trusted asset registration is external; pin its exact original upload checksum.
    modelark_reference_asset_uri: str = ""
    modelark_reference_asset_sha256: str = ""

    # Runway Seedance 2.5 evaluation provider (experimental; off in every environment by default).
    # Pricing defaults are Runway list prices that must be confirmed in the account before enabling.
    runway_evaluation_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("RUNWAY_EVALUATION_ENABLED"),
        description="Allow explicitly selected Runway Seedance 2.5 evaluation submissions",
    )
    runway_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("RUNWAY_API_KEY", "RUNWAYML_API_SECRET"),
        description="Server-only Runway Developer API key",
    )
    runway_api_base_url: str = Field(
        default="https://api.dev.runwayml.com",
        validation_alias=AliasChoices("RUNWAY_API_BASE_URL"),
    )
    runway_api_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        le=120,
        validation_alias=AliasChoices("RUNWAY_API_TIMEOUT_SECONDS"),
    )
    runway_output_allowed_hosts: str = Field(
        default="",
        validation_alias=AliasChoices("RUNWAY_OUTPUT_ALLOWED_HOSTS"),
        description="Comma-separated exact hosts or *.suffix patterns allowed for task output downloads",
    )
    runway_output_max_bytes: int = Field(
        default=150 * 1024 * 1024,
        ge=1024 * 1024,
        validation_alias=AliasChoices("RUNWAY_OUTPUT_MAX_BYTES"),
    )
    runway_output_download_timeout_seconds: float = Field(
        default=180.0,
        gt=0,
        le=900,
        validation_alias=AliasChoices("RUNWAY_OUTPUT_DOWNLOAD_TIMEOUT_SECONDS"),
    )
    runway_evaluation_operator_emails: str = Field(
        default="",
        validation_alias=AliasChoices("RUNWAY_EVALUATION_OPERATOR_EMAILS"),
        description="Comma-separated operator emails allowed to start paid Runway evaluations",
    )
    runway_evaluation_allowed_resolutions: str = Field(
        default="720p,1080p",
        validation_alias=AliasChoices("RUNWAY_EVALUATION_ALLOWED_RESOLUTIONS"),
        description="Seedance 2.5 resolutions allowed for evaluations; 480p is a screening tier only",
    )
    runway_seedance_credits_per_second_480p: int = Field(
        default=20, ge=1, validation_alias=AliasChoices("RUNWAY_SEEDANCE_CREDITS_PER_SECOND_480P")
    )
    runway_seedance_credits_per_second_720p: int = Field(
        default=30, ge=1, validation_alias=AliasChoices("RUNWAY_SEEDANCE_CREDITS_PER_SECOND_720P")
    )
    runway_seedance_credits_per_second_1080p: int = Field(
        default=68, ge=1, validation_alias=AliasChoices("RUNWAY_SEEDANCE_CREDITS_PER_SECOND_1080P")
    )
    runway_seedance_minimum_credits: int = Field(
        default=80, ge=0, validation_alias=AliasChoices("RUNWAY_SEEDANCE_MINIMUM_CREDITS")
    )
    runway_usd_per_credit: Decimal = Field(
        default=Decimal("0.01"), gt=0, validation_alias=AliasChoices("RUNWAY_USD_PER_CREDIT")
    )
    runway_evaluation_max_credits_per_run: int = Field(
        default=600,
        ge=1,
        validation_alias=AliasChoices("RUNWAY_EVALUATION_MAX_CREDITS_PER_RUN"),
    )
    runway_evaluation_daily_credit_limit: int = Field(
        default=2000,
        ge=1,
        validation_alias=AliasChoices("RUNWAY_EVALUATION_DAILY_CREDIT_LIMIT"),
        description="Runway credits reservable per Pacific day in the shared provider quota ledger",
    )
    runway_evaluation_max_active: int = Field(
        default=1,
        ge=1,
        le=5,
        validation_alias=AliasChoices("RUNWAY_EVALUATION_MAX_ACTIVE"),
    )
    runway_evaluation_min_submit_interval_seconds: int = Field(
        default=30,
        ge=0,
        validation_alias=AliasChoices("RUNWAY_EVALUATION_MIN_SUBMIT_INTERVAL_SECONDS"),
    )
    runway_poll_interval_seconds: int = Field(
        default=10,
        ge=5,
        validation_alias=AliasChoices("RUNWAY_POLL_INTERVAL_SECONDS"),
    )
    runway_poll_max_age_seconds: int = Field(
        default=7200,
        ge=600,
        validation_alias=AliasChoices("RUNWAY_POLL_MAX_AGE_SECONDS"),
    )

    # Caption reliability
    value_caption_informative_mode: bool = Field(
        default=True,
        description="Prefer informative captions for value posts and fall back deterministically when LLM output is weak",
    )
    value_caption_block_on_publish: bool = Field(
        default=False,
        description="Block publish dispatch for value posts whose captions still require review",
    )
    
    # Social Media
    tiktok_client_key: str = Field(default="", description="TikTok client key")
    tiktok_client_secret: str = Field(default="", description="TikTok client secret")
    tiktok_redirect_uri: str = Field(default="", description="TikTok OAuth callback URL")
    tiktok_environment: Literal["sandbox", "production"] = Field(
        default="sandbox",
        description="TikTok environment for app integrations",
    )
    tiktok_sandbox_account: str = Field(default="", description="Authorized TikTok sandbox account handle")
    instagram_access_token: str = Field(default="", description="Instagram access token")
    # Meta must be provided by the deployment environment; do not fall back to a stale app id/secret.
    meta_app_id: str = Field(default="", description="Meta app ID for Instagram Login")
    meta_app_secret: str = Field(default="", description="Meta app secret")
    meta_redirect_uri: str = Field(default="", description="OAuth callback URL for Meta login")
    app_url: str = Field(default="", description="Public application base URL")
    privacy_policy_url: str = Field(default="", description="Privacy policy URL")
    terms_url: str = Field(default="", description="Terms URL")
    token_encryption_key: str = Field(default="", description="Secret for provider token encryption at rest")

    # Webflow
    webflow_api_token: str = Field("", description="Webflow site-level API token")
    webflow_collection_id: str = Field("", description="Webflow CMS collection ID for blog posts")
    webflow_site_id: str = Field("", description="Webflow site ID for publish triggers")

    # Cron Security
    cron_secret: str = Field("", description="Secret for cron endpoint authentication")

    # Auth
    allowed_email_domain: str = Field("lippelift.de", description="Email domain allowed for login")
    allowed_emails: str = Field(
        "caposk817@gmail.com,sarahlippe8@gmail.com",
        description="Comma-separated list of explicitly allowed emails",
    )
    reviewer_login_email: str = Field(
        "",
        description="Optional fixed reviewer account email for passwordless review-only login",
    )
    reviewer_login_token: str = Field(
        "",
        description="Secret token that unlocks the reviewer login route",
    )
    session_cookie_name: str = Field("ff_session", description="Name of the session cookie")
    session_max_age: int = Field(2592000, description="Session cookie max age in seconds (default 30 days)")
    auth_otp_code_length: int = Field(8, ge=6, le=10, description="Expected Supabase email OTP length")
    bypass_auth_in_development: bool = Field(
        False,
        description="Skip end-user auth in development so local test runs do not depend on Supabase rate limits",
    )
    
    @field_validator("supabase_url")
    @classmethod
    def validate_supabase_url(cls, v):
        if not v.startswith("https://"):
            raise ValueError("Supabase URL must start with https://")
        return v.rstrip("/")

    @model_validator(mode="after")
    def validate_supabase_credentials(self) -> "Settings":
        if not self.supabase_key:
            raise ValueError("SUPABASE_KEY, SUPABASE_SERVICE_KEY, or SUPABASE_SERVICE_ROLE_KEY must be set")
        if not self.supabase_service_key:
            raise ValueError("SUPABASE_SERVICE_KEY or SUPABASE_SERVICE_ROLE_KEY must be set")
        if self.environment == "production" and not self.app_url:
            raise ValueError("APP_URL must be set in production for host validation")
        return self

    @field_validator("cloudflare_r2_public_base_url")
    @classmethod
    def validate_r2_public_base_url(cls, v):
        if not v.startswith("https://"):
            raise ValueError("Cloudflare R2 public base URL must start with https://")
        return v.rstrip("/")

    @field_validator("app_url", "privacy_policy_url", "terms_url", "tiktok_redirect_uri")
    @classmethod
    def validate_optional_urls(cls, v):
        if not v:
            return v
        if not (v.startswith("https://") or v.startswith("http://localhost")):
            raise ValueError("Integration URLs must start with https:// or use localhost for local callbacks")
        return v.rstrip("/")

    @field_validator(
        "semantic_scene_identity_min_confidence",
        "semantic_video_identity_min_confidence",
    )
    @classmethod
    def validate_semantic_identity_confidence(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Semantic identity confidence must be finite.")
        return value

    @field_validator("runway_evaluation_allowed_resolutions")
    @classmethod
    def validate_runway_resolutions(cls, value: str) -> str:
        entries = [entry.strip().lower() for entry in str(value or "").split(",") if entry.strip()]
        unsupported = sorted(set(entries) - {"480p", "720p", "1080p"})
        if unsupported:
            raise ValueError(f"Unsupported Runway Seedance 2.5 resolutions: {', '.join(unsupported)}")
        return ",".join(entries)

    @field_validator("runway_api_base_url")
    @classmethod
    def validate_runway_base_url(cls, value: str) -> str:
        if not str(value or "").startswith("https://"):
            raise ValueError("Runway API base URL must start with https://")
        return str(value).rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"
    
    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def is_auth_bypassed(self) -> bool:
        return self.is_development and self.bypass_auth_in_development


# Singleton compatibility hook retained for tests and older imports.
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Load settings from the current environment."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def fingerprint_secret(value: str, *, prefix_length: int = 12) -> str:
    """Return a stable fingerprint for a secret without exposing the secret."""
    if not value:
        return "unset"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:prefix_length]


def google_ai_context_fingerprint(settings: Optional[Settings] = None) -> dict[str, Any]:
    """Summarize the active Google AI context for startup logging."""
    resolved = settings or get_settings()
    return {
        "gemini_provider": resolved.gemini_provider,
        "gemini_deep_research_provider": resolved.gemini_deep_research_provider,
        "gemini_api_fallback_enabled": resolved.gemini_api_fallback_enabled,
        "gemini_api_key_fingerprint": fingerprint_secret(resolved.gemini_api_key),
        "gemini_api_key_present": bool(resolved.gemini_api_key),
        "vertex_ai_project_id": resolved.vertex_ai_project_id or "unset",
        "vertex_ai_location": resolved.vertex_ai_location,
        "vertex_grounded_research_location": resolved.vertex_grounded_research_location,
        "google_application_credentials_configured": bool(resolve_google_application_credentials_path(resolved)),
    }


def _safe_is_file(path: Path) -> bool:
    """Return True only for a regular file, treating access denials as absence.

    Restricted environments (sandboxes, hardened CI/containers) may deny ``stat()``
    on credential paths such as ``~/.config/gcloud``. ``Path.is_file()`` swallows
    "not found" but re-raises ``PermissionError``; a credential probe must degrade
    to "not configured" instead of crashing application startup.
    """
    try:
        return path.is_file()
    except OSError:
        return False


def resolve_google_application_credentials_path(settings: Optional[Settings] = None) -> Optional[str]:
    """Return a usable ADC path when one is configured or present in the standard Cloud SDK location."""
    resolved = settings or get_settings()

    explicit = (getattr(resolved, "google_application_credentials", "") or "").strip() or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if explicit and _safe_is_file(Path(explicit).expanduser()):
        return str(Path(explicit).expanduser())

    inline_json = (
        (getattr(resolved, "google_application_credentials_json", "") or "").strip()
        or os.getenv("GOOGLE_APPLICATION_CREDENTIALS_JSON", "").strip()
    )
    if not inline_json and explicit.startswith("{"):
        inline_json = explicit

    if inline_json:
        materialized_path = _materialize_google_adc_json(inline_json)
        if materialized_path:
            return materialized_path

    default_adc = Path.home() / ".config" / "gcloud" / "application_default_credentials.json"
    if _safe_is_file(default_adc):
        return str(default_adc)

    return None


def _materialize_google_adc_json(raw_json: str) -> Optional[str]:
    payload = (raw_json or "").strip()
    if not payload:
        return None

    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    target = Path(tempfile.gettempdir()) / f"aiugc-google-adc-{digest}.json"
    if not target.exists():
        target.write_text(payload, encoding="utf-8")
        target.chmod(0o600)
    return str(target)
