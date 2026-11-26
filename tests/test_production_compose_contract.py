from pathlib import Path

import yaml

from app.core.config import Settings

COMPOSE_PATH = Path(__file__).resolve().parents[1] / "docker-compose.production.yml"
LEGACY_COMPOSE_PATHS = [
    Path(__file__).resolve().parents[1] / "docker-compose.yml",
    Path(__file__).resolve().parents[1] / "docker-compose.yaml",
]
DEPLOY_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "deploy" / "production.sh"
WORKFLOW_PATH = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "deploy-production.yml"


def test_settings_respect_app_env_file_override(monkeypatch, tmp_path: Path):
    env_file = tmp_path / ".env.production"
    env_file.write_text(
        "\n".join(
            [
                "SUPABASE_URL=https://example.supabase.co",
                "SUPABASE_KEY=public-key",
                "SUPABASE_SERVICE_KEY=service-key",
                "CLOUDFLARE_R2_PUBLIC_BASE_URL=https://r2.example.com",
                "APP_URL=https://example.com",
                "ENVIRONMENT=production",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_ENV_FILE", str(env_file))
    settings = Settings()
    assert settings.app_url == "https://example.com"
    assert settings.environment == "production"


def test_example_production_env_lists_required_live_keys():
    env_text = Path(__file__).resolve().parents[1].joinpath(".env.production.example").read_text(encoding="utf-8")
    required = [
        "SUPABASE_URL=",
        "SUPABASE_SERVICE_KEY=",
        "GOOGLE_APPLICATION_CREDENTIALS_JSON=",
        "APP_URL=",
        "ENVIRONMENT=production",
        "TIKTOK_ENVIRONMENT=production",
        "VERTEX_AI_PROJECT_ID=",
        "CLOUDFLARE_R2_BUCKET_NAME=",
    ]
    for item in required:
        assert item in env_text


def test_production_vertex_config_targets_current_google_cloud_identity():
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert '"VERTEX_AI_PROJECT_ID": "project-a18fb065-f675-4af7-970"' in workflow_text
    assert (
        '"VERTEX_AI_OUTPUT_GCS_URI": '
        '"gs://project-a18fb065-f675-4af7-970-vertex-output/"'
    ) in workflow_text
    assert '"VERTEX_REQUIRED_PRINCIPAL_EMAIL": "sarahlippe2026@gmail.com"' in workflow_text
    assert "project-402e0012-e068-462f-acf" not in workflow_text


def test_production_compose_uses_repo_build_and_server_env_file():
    compose_text = COMPOSE_PATH.read_text(encoding="utf-8")
    data = yaml.safe_load(compose_text)
    web = data["services"]["web"]
    worker = data["services"]["worker"]
    assert web["build"]["context"] == "."
    assert worker["build"]["context"] == "."
    assert any(".env.production" in entry for entry in web["env_file"])
    assert web["environment"]["DISABLE_BACKGROUND_SCHEDULERS"] == "${DISABLE_BACKGROUND_SCHEDULERS:-true}"
    assert web["environment"]["DISABLE_STARTUP_RECOVERY_CHECKS"] == "${DISABLE_STARTUP_RECOVERY_CHECKS:-true}"
    assert web["environment"]["VEO_ENABLE_SEGMENTED_ROUTE"] == "${VEO_ENABLE_SEGMENTED_ROUTE:-true}"
    assert worker["environment"]["VEO_ENABLE_SEGMENTED_ROUTE"] == "${VEO_ENABLE_SEGMENTED_ROUTE:-true}"
    assert "DOCKER_BUILD_CONTEXT" not in compose_text
    assert "/opt/aiugc-prod/.env.production" not in compose_text
    assert '${TRAEFIK_HOST_RULE:-Host(`lippelift.xyz`)}' in compose_text
    assert "srv1498567.hstgr.cloud" not in compose_text
    assert "TRAEFIK_HOST_RULE" in compose_text
    assert "TRAEFIK_ENTRYPOINTS" in compose_text
    assert "TRAEFIK_CERTRESOLVER" in compose_text
    assert "traefik.http.routers.lippelift-prod-web-v4.rule" in compose_text
    assert "TRAEFIK_NETWORK" not in compose_text
    assert "external: true" not in compose_text


def test_production_compose_web_healthcheck_uses_database_independent_livez():
    data = yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))
    healthcheck = data["services"]["web"]["healthcheck"]
    command = " ".join(healthcheck["test"])
    assert "/livez" in command
    assert "/health" not in command


def test_all_compose_contracts_run_the_dedicated_semantic_video_worker():
    paths = [
        COMPOSE_PATH,
        *LEGACY_COMPOSE_PATHS,
        Path(__file__).resolve().parents[1] / "docker-compose.hostinger-runtime.yaml",
    ]
    for path in paths:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        worker = data["services"]["semantic-video-worker"]
        command = worker.get("environment", {}).get("SERVICE_CMD") or worker.get("command")
        assert "workers.semantic_video_worker" in str(command)


def test_all_compose_contracts_run_the_dedicated_semantic_scene_image_worker():
    paths = [
        COMPOSE_PATH,
        *LEGACY_COMPOSE_PATHS,
        Path(__file__).resolve().parents[1] / "docker-compose.hostinger-runtime.yaml",
    ]
    for path in paths:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        worker = data["services"]["semantic-scene-image-worker"]
        command = worker.get("environment", {}).get("SERVICE_CMD") or worker.get("command")
        assert "workers.semantic_scene_image_worker" in str(command)


def test_all_compose_contracts_run_one_dedicated_publish_scheduler():
    paths = [
        COMPOSE_PATH,
        *LEGACY_COMPOSE_PATHS,
        Path(__file__).resolve().parents[1] / "docker-compose.hostinger-runtime.yaml",
    ]
    for path in paths:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        scheduler = data["services"]["publish-scheduler"]
        command = scheduler.get("environment", {}).get("SERVICE_CMD") or scheduler.get("command")
        assert "workers.publish_scheduler" in str(command)

        web = data["services"]["web"]
        assert str(web["environment"]["DISABLE_BACKGROUND_SCHEDULERS"]).lower() in {
            "true",
            "${disable_background_schedulers:-true}",
        }


def test_github_deploy_renders_dedicated_semantic_video_worker():
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert '"  semantic-video-worker:"' in workflow_text
    assert '"    command: python -m workers.semantic_video_worker"' in workflow_text


def test_github_deploy_renders_dedicated_semantic_scene_image_worker():
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert '"  semantic-scene-image-worker:"' in workflow_text
    assert '"    command: python -m workers.semantic_scene_image_worker"' in workflow_text


def test_github_deploy_renders_dedicated_publish_scheduler():
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert '"  publish-scheduler:"' in workflow_text
    assert '"    command: python -m workers.publish_scheduler"' in workflow_text


def test_legacy_compose_files_follow_production_build_contract():
    assert LEGACY_COMPOSE_PATHS[0].read_text(encoding="utf-8") == LEGACY_COMPOSE_PATHS[1].read_text(encoding="utf-8")
    for path in LEGACY_COMPOSE_PATHS:
        compose_text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(compose_text)
        web = data["services"]["web"]
        worker = data["services"]["worker"]
        assert web["build"]["context"] == "."
        assert worker["build"]["context"] == "."
        assert any(".env.production" in entry for entry in web["env_file"])
        assert web["environment"]["DISABLE_BACKGROUND_SCHEDULERS"] == "${DISABLE_BACKGROUND_SCHEDULERS:-true}"
        assert web["environment"]["DISABLE_STARTUP_RECOVERY_CHECKS"] == "${DISABLE_STARTUP_RECOVERY_CHECKS:-true}"
        assert web["environment"]["VEO_ENABLE_SEGMENTED_ROUTE"] == "${VEO_ENABLE_SEGMENTED_ROUTE:-true}"
        assert worker["environment"]["VEO_ENABLE_SEGMENTED_ROUTE"] == "${VEO_ENABLE_SEGMENTED_ROUTE:-true}"
        semantic_worker = data["services"]["semantic-video-worker"]
        assert semantic_worker["environment"]["SEMANTIC_VIDEO_WORKER_CONCURRENCY"] == "${SEMANTIC_VIDEO_WORKER_CONCURRENCY:-2}"
        assert "DOCKER_BUILD_CONTEXT" not in compose_text
        assert "git clone" not in compose_text
        assert '${TRAEFIK_HOST_RULE:-Host(`lippelift.xyz`)}' in compose_text
        assert "TRAEFIK_NETWORK" not in compose_text
        assert "traefik.http.routers.lippelift-prod-web-v4.rule" in compose_text


def test_production_deploy_script_contract():
    script_text = DEPLOY_SCRIPT_PATH.read_text(encoding="utf-8")
    required = [
        "git fetch origin main",
        "git merge --ff-only origin/main",
        "COMPOSE_CMD=(docker compose)",
        "command -v docker-compose",
        'echo "Neither \'docker compose\' nor \'docker-compose\' is available on the production host."',
        '--env-file "$ENV_FILE"',
        'up -d --build --remove-orphans',
        '"${COMPOSE_CMD[@]}" -f docker-compose.production.yml',
        'curl --fail --silent --show-error --connect-timeout 2 --max-time 5 "$LOCAL_HEALTHCHECK_URL"',
        'curl --fail --silent --show-error --connect-timeout 5 --max-time 10 "$READINESSCHECK_URL"',
    ]
    for item in required:
        assert item in script_text
    assert 'HEALTHCHECK_URL="${HEALTHCHECK_URL:-https://lippelift.xyz/livez}"' in script_text
    assert 'READINESSCHECK_URL="${READINESSCHECK_URL:-https://lippelift.xyz/health}"' in script_text


def test_hostinger_runtime_checkout_tracks_remote_main():
    compose_text = (Path(__file__).resolve().parents[1] / "docker-compose.hostinger-runtime.yaml").read_text(encoding="utf-8")
    assert 'git checkout -f -B "$$repo_ref" "origin/$$repo_ref"' in compose_text
    assert 'git reset --hard "origin/$$repo_ref"' in compose_text
    assert "traefik.http.routers.lippelift-prod-web-v4.rule" in compose_text
    assert "TIKTOK_ENVIRONMENT: ${TIKTOK_ENVIRONMENT:-production}" in compose_text
    assert "VEO_ENABLE_SEGMENTED_ROUTE: ${VEO_ENABLE_SEGMENTED_ROUTE:-true}" in compose_text
    assert "SEMANTIC_VIDEO_WORKER_CONCURRENCY: ${SEMANTIC_VIDEO_WORKER_CONCURRENCY:-2}" in compose_text
    assert "external: true" not in compose_text


def test_hostinger_runtime_web_healthcheck_uses_database_independent_livez():
    data = yaml.safe_load((Path(__file__).resolve().parents[1] / "docker-compose.hostinger-runtime.yaml").read_text(encoding="utf-8"))
    healthcheck = data["services"]["web"]["healthcheck"]
    command = " ".join(healthcheck["test"])
    assert "/livez" in command
    assert "/health" not in command


def test_github_action_deploys_on_push_to_main():
    data = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    assert data["name"] == "Deploy Production"
    workflow_on = data.get("on", data.get(True))
    assert workflow_on["push"]["branches"] == ["main"]
    assert data["jobs"]["deploy"]["environment"] == "production"
    assert data["permissions"]["packages"] == "write"
    assert data["jobs"]["deploy"]["env"]["HOSTINGER_VPS_ID"] == "1498567"
    assert data["jobs"]["deploy"]["env"]["HOSTINGER_PROJECT_NAME"] == "aiugc-prod"
    steps = data["jobs"]["deploy"]["steps"]
    step_text = "\n".join(str(step) for step in steps)
    assert "actions/checkout@v5" in step_text
    assert "docker/login-action@v3" in step_text
    assert "docker/build-push-action@v6" in step_text
    assert "ghcr.io/${GITHUB_REPOSITORY_OWNER}/aiugc-prod" in step_text
    assert "HOSTINGER_API_TOKEN" in step_text
    assert "/api/vps/v1/virtual-machines/{vps_id}/docker" in step_text
    assert "\"project_name\": os.environ[\"HOSTINGER_PROJECT_NAME\"]" in step_text
    assert '"TIKTOK_ENVIRONMENT": "production"' in step_text
    assert '"SEO_TOPIC_CATALOG_ENABLED": "true"' in step_text
    assert '"SEMANTIC_VIDEO_WORKER_CONCURRENCY": "2"' in step_text
    assert "Host(`www.lippelift.xyz`) || Host(`srv1498567.hstgr.cloud`)" in step_text
    assert "Triggered Hostinger action" in step_text
    assert "wait_for_url https://lippelift.xyz/health" in step_text
    assert "Production video routing verified" in step_text
    assert 'live_payload.get("environment") != "production"' in step_text
    assert 'health_payload.get("status") != "healthy"' in step_text
    assert 'checks.get("semantic_scene_image_worker") != "ok"' in step_text
    assert "Production database and semantic scene-image worker readiness verified" in step_text
    assert "tier_32_route" in step_text
    assert "veo_segmented" in step_text
    assert "Production readiness is degraded" not in step_text
    assert "appleboy/ssh-action" not in step_text
    assert "scripts/deploy/production.sh" not in step_text
    assert "Validate production deploy config" in step_text
    assert "Require production database RPC contracts before cutover" in step_text
    assert "semantic_scene_image_jobs" in step_text
    assert (
        "?select=batch_id,expected_run_id,max_attempts,provider_attempt_count,deadline_at,heartbeat_at"
        in step_text
    )
    assert "/rpc/authorize_semantic_scene_image_provider_attempt" in step_text
    assert "/rpc/apply_post_qa_decision" in step_text
    assert "/rpc/finalize_semantic_scene_image_job" in step_text
    assert "/rpc/heartbeat_semantic_scene_image_worker" in step_text
    assert "/rpc/probe_semantic_scene_image_queue" in step_text
    assert "Missing HOSTINGER_API_TOKEN" in step_text
    assert "PROD_MAGNIFIC_API_KEY" in step_text
    assert "Missing PROD_MAGNIFIC_API_KEY" in step_text


def test_github_deploy_additively_merges_allowed_emails():
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert "PROD_ADDITIONAL_ALLOWED_EMAILS: ${{ secrets.PROD_ADDITIONAL_ALLOWED_EMAILS }}" in workflow_text
    assert 'env_map.get("ALLOWED_EMAILS", "")' in workflow_text
    assert 'os.environ.get("PROD_ADDITIONAL_ALLOWED_EMAILS", "")' in workflow_text
    assert 'env_map["ALLOWED_EMAILS"] = ",".join(allowed_emails)' in workflow_text
