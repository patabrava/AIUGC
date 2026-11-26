from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest

import app.adapters.vertex_ai_client as vertex_module
from app.adapters.vertex_ai_client import VertexAIClient
from app.core.errors import ThirdPartyError, ValidationError
from app.features.posts.prompt_builder import VEO_NEGATIVE_PROMPT


@pytest.fixture(autouse=True)
def isolated_video_submission_gate(monkeypatch):
    monkeypatch.setattr(vertex_module, "_VEO_SUBMIT_GATE", vertex_module._VeoSubmitGate())
    monkeypatch.setattr(vertex_module, "_VEO_SUBMIT_INTERVAL_SECONDS", 0.0)


def _settings(enabled: bool = True):
    return SimpleNamespace(
        vertex_ai_enabled=enabled,
        vertex_ai_project_id="test-project" if enabled else "",
        vertex_ai_location="us-central1",
    )


def _fresh_client():
    VertexAIClient._instance = None
    return VertexAIClient()


def _gemini_response(status_code, *, body="", retry_after=None, json_body=None):
    response = MagicMock()
    response.status_code = status_code
    response.text = body
    response.headers = {}
    if retry_after is not None:
        response.headers["Retry-After"] = retry_after
    response.json.return_value = json_body or {
        "candidates": [{"content": {"parts": [{"text": "accepted"}]}}]
    }
    return response


def _gemini_post_client(monkeypatch, responses):
    import app.adapters.vertex_gemini_client as gemini_module

    client = object.__new__(gemini_module.VertexGeminiClient)
    client._initialized = True
    mock_http = MagicMock()
    mock_http.post.side_effect = responses
    client._http_client = mock_http
    client._http_client_generation = 0
    monkeypatch.setattr(client, "_ensure_configured", lambda: None)
    monkeypatch.setattr(
        client,
        "_build_generate_content_url",
        lambda **_kwargs: "https://vertex.test/generateContent",
    )
    monkeypatch.setattr(
        client,
        "_build_headers",
        lambda include_json=False, deadline_at=None: {
            "Authorization": "Bearer stable-token",
            "Content-Type": "application/json",
        },
    )
    return gemini_module, client, mock_http


def test_submit_text_video_posts_vertex_rest_payload():
    mock_response = MagicMock()
    mock_response.json.return_value = {"name": "operation-123"}
    mock_response.raise_for_status.return_value = None

    mock_credentials = SimpleNamespace(token="token", expired=False)
    mock_http = MagicMock()
    mock_http.post.return_value = mock_response

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)), \
        patch("app.adapters.vertex_ai_client.Request"), \
        patch("app.adapters.vertex_ai_client.httpx.Client", return_value=mock_http):
        client = _fresh_client()
        result = client.submit_text_video(
            prompt="A product spins on a table.",
            correlation_id="corr-1",
            aspect_ratio="9:16",
            duration_seconds=8,
        )

    assert result["status"] == "submitted"
    assert result["operation_id"] == "operation-123"
    mock_http.post.assert_called_once()
    call_kwargs = mock_http.post.call_args.kwargs
    assert call_kwargs["json"]["parameters"]["aspectRatio"] == "9:16"
    assert call_kwargs["json"]["parameters"]["durationSeconds"] == 8
    assert call_kwargs["headers"]["x-goog-user-project"] == "test-project"


def test_submit_text_video_uses_quota_project_on_google_auth():
    mock_response = MagicMock()
    mock_response.json.return_value = {"name": "operation-123"}
    mock_response.raise_for_status.return_value = None

    mock_credentials = SimpleNamespace(token="token", expired=False)
    mock_http = MagicMock()
    mock_http.post.return_value = mock_response

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)) as mock_default, \
        patch("app.adapters.vertex_ai_client.Request"), \
        patch("app.adapters.vertex_ai_client.httpx.Client", return_value=mock_http):
        client = _fresh_client()
        client.submit_text_video(
            prompt="A product spins on a table.",
            correlation_id="corr-1",
            aspect_ratio="9:16",
            duration_seconds=8,
        )

    assert mock_default.call_args.kwargs["quota_project_id"] == "test-project"


def test_get_credentials_wraps_with_quota_project_when_available():
    wrapped_credentials = SimpleNamespace(token="token", expired=False)
    mock_credentials = SimpleNamespace(
        token="token",
        expired=False,
        with_quota_project=MagicMock(return_value=wrapped_credentials),
    )

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)), \
        patch("app.adapters.vertex_ai_client.Request"):
        client = _fresh_client()
        creds = client._get_credentials()

    assert creds is wrapped_credentials
    mock_credentials.with_quota_project.assert_called_once_with("test-project")


def test_submit_image_video_accepts_image_bytes():
    mock_response = MagicMock()
    mock_response.json.return_value = {"name": "operation-456"}
    mock_response.raise_for_status.return_value = None

    mock_credentials = SimpleNamespace(token="token", expired=False)
    mock_http = MagicMock()
    mock_http.post.return_value = mock_response

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)), \
        patch("app.adapters.vertex_ai_client.Request"), \
        patch("app.adapters.vertex_ai_client.httpx.Client", return_value=mock_http):
        client = _fresh_client()
        result = client.submit_image_video(
            prompt="A cinematic reveal.",
            image_bytes=b"fake-bytes",
            mime_type="image/jpeg",
            correlation_id="corr-2",
            aspect_ratio="16:9",
            duration_seconds=8,
        )

    assert result["status"] == "submitted"
    assert result["operation_id"] == "operation-456"
    call_kwargs = mock_http.post.call_args.kwargs
    assert call_kwargs["json"]["instances"][0]["image"]["bytesBase64Encoded"]
    assert call_kwargs["json"]["instances"][0]["image"]["mimeType"] == "image/jpeg"


def test_submit_image_video_accepts_negative_prompt():
    mock_response = MagicMock()
    mock_response.json.return_value = {"name": "operation-456"}
    mock_response.raise_for_status.return_value = None

    mock_credentials = SimpleNamespace(token="token", expired=False)
    mock_http = MagicMock()
    mock_http.post.return_value = mock_response

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)), \
        patch("app.adapters.vertex_ai_client.Request"), \
        patch("app.adapters.vertex_ai_client.httpx.Client", return_value=mock_http):
        client = _fresh_client()
        client.submit_image_video(
            prompt="A locked talking-head continuation.",
            image_bytes=b"approved-frame",
            mime_type="image/png",
            correlation_id="corr-2",
            aspect_ratio="9:16",
            duration_seconds=6,
            negative_prompt="different room, camera zoom, changed wardrobe",
            seed=240712,
        )

    payload = mock_http.post.call_args.kwargs["json"]
    assert payload == {
        "instances": [
            {
                "prompt": "A locked talking-head continuation.",
                "image": {
                    "bytesBase64Encoded": "YXBwcm92ZWQtZnJhbWU=",
                    "mimeType": "image/png",
                },
            }
        ],
        "parameters": {
            "aspectRatio": "9:16",
            "durationSeconds": 6,
            "negativePrompt": "different room, camera zoom, changed wardrobe",
            "seed": 240712,
        },
    }
    instance = payload["instances"][0]
    assert not ({"referenceImages", "video", "lastFrame"} & set(instance))


def test_submit_image_video_sends_explicit_one_output_audio_and_resolution_contract():
    mock_response = MagicMock()
    mock_response.json.return_value = {"name": "operation-one-output"}
    mock_response.raise_for_status.return_value = None
    mock_http = MagicMock()
    mock_http.post.return_value = mock_response
    mock_credentials = SimpleNamespace(token="token", expired=False)

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)), \
        patch("app.adapters.vertex_ai_client.Request"), \
        patch("app.adapters.vertex_ai_client.httpx.Client", return_value=mock_http):
        client = _fresh_client()
        client.submit_image_video(
            prompt="One approved-frame take.",
            image_bytes=b"approved-frame",
            mime_type="image/png",
            correlation_id="corr-one",
            aspect_ratio="9:16",
            duration_seconds=8,
            model="veo-3.1-generate-001",
            sample_count=1,
            generate_audio=True,
            resolution="720p",
        )

    parameters = mock_http.post.call_args.kwargs["json"]["parameters"]
    assert parameters["sampleCount"] == 1
    assert parameters["generateAudio"] is True
    assert parameters["resolution"] == "720p"


@pytest.mark.parametrize("sample_count", [0, 5, True])
def test_submit_image_video_rejects_invalid_explicit_sample_count(sample_count):
    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.httpx.Client"):
        client = _fresh_client()
        with pytest.raises(ValidationError, match="sample count"):
            client.submit_image_video(
                prompt="One take.",
                image_bytes=b"approved-frame",
                mime_type="image/png",
                correlation_id="corr-invalid-count",
                aspect_ratio="9:16",
                duration_seconds=8,
                sample_count=sample_count,
            )


def test_submit_text_video_accepts_reference_images():
    mock_response = MagicMock()
    mock_response.json.return_value = {"name": "operation-reference-images"}
    mock_response.raise_for_status.return_value = None

    mock_credentials = SimpleNamespace(token="token", expired=False)
    mock_http = MagicMock()
    mock_http.post.return_value = mock_response

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)), \
        patch("app.adapters.vertex_ai_client.Request"), \
        patch("app.adapters.vertex_ai_client.httpx.Client", return_value=mock_http):
        client = _fresh_client()
        result = client.submit_text_video(
            prompt="The same actor speaks in a kitchen.",
            correlation_id="corr-ref",
            aspect_ratio="9:16",
            duration_seconds=8,
            reference_images=[
                {"mime_type": "image/png", "data_base64": "ZnJvbnQ="},
                {"mime_type": "image/jpeg", "data_base64": "cHJvZmlsZQ=="},
            ],
        )

    assert result["operation_id"] == "operation-reference-images"
    call_kwargs = mock_http.post.call_args.kwargs
    assert call_kwargs["json"]["instances"][0]["referenceImages"] == [
        {
            "image": {
                "bytesBase64Encoded": "ZnJvbnQ=",
                "mimeType": "image/png",
            },
            "referenceType": "asset",
        },
        {
            "image": {
                "bytesBase64Encoded": "cHJvZmlsZQ==",
                "mimeType": "image/jpeg",
            },
            "referenceType": "asset",
        },
    ]


def test_submit_video_extension_uses_gcs_uri_and_storage_uri():
    mock_response = MagicMock()
    mock_response.json.return_value = {"name": "operation-vertex-ext"}
    mock_response.raise_for_status.return_value = None

    mock_credentials = SimpleNamespace(token="token", expired=False)
    mock_http = MagicMock()
    mock_http.post.return_value = mock_response

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)), \
        patch("app.adapters.vertex_ai_client.Request"), \
        patch("app.adapters.vertex_ai_client.httpx.Client", return_value=mock_http):
        client = _fresh_client()
        result = client.submit_video_extension(
            prompt="Continue the scene.",
            video_uri="gs://bucket/input/base.mp4",
            video_mime_type="video/mp4",
            correlation_id="corr-ext",
            aspect_ratio="9:16",
            duration_seconds=7,
            output_gcs_uri="gs://bucket/output/",
        )

    assert result["status"] == "submitted"
    assert result["operation_id"] == "operation-vertex-ext"
    call_kwargs = mock_http.post.call_args.kwargs
    assert call_kwargs["json"]["instances"][0]["video"]["gcsUri"] == "gs://bucket/input/base.mp4"
    assert call_kwargs["json"]["instances"][0]["video"]["mimeType"] == "video/mp4"
    assert call_kwargs["json"]["parameters"]["durationSeconds"] == 7
    assert call_kwargs["json"]["parameters"]["storageUri"] == "gs://bucket/output/"


def test_vertex_text_payload_includes_seed_and_negative_prompt():
    client = VertexAIClient()
    payload = client._build_request_payload(
        prompt="Starte das Video.",
        aspect_ratio="9:16",
        duration_seconds=8,
        output_gcs_uri="gs://bucket/output/",
        negative_prompt=VEO_NEGATIVE_PROMPT,
        seed=12345,
    )

    params = payload["parameters"]
    assert params["negativePrompt"] == VEO_NEGATIVE_PROMPT
    assert "burned-in subtitles" in params["negativePrompt"]
    assert "speech transcription overlays" in params["negativePrompt"]
    assert params["seed"] == 12345


def test_vertex_extension_payload_includes_seed_and_negative_prompt():
    client = VertexAIClient()
    payload = client._build_extension_request_payload(
        prompt="Weiterer Satz.",
        video_uri="gs://bucket/input.mp4",
        video_mime_type="video/mp4",
        aspect_ratio="9:16",
        duration_seconds=7,
        output_gcs_uri="gs://bucket/output/",
        negative_prompt="music bed, background voices",
        seed=12345,
    )

    params = payload["parameters"]
    assert params["negativePrompt"] == "music bed, background voices"
    assert params["seed"] == 12345


def test_check_operation_status_returns_video_uri():
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "done": True,
        "response": {
            "videos": [
                {
                    "gcsUri": "gs://bucket/result.mp4",
                }
            ]
        },
    }
    mock_response.raise_for_status.return_value = None

    mock_credentials = SimpleNamespace(token="token", expired=False)
    mock_http = MagicMock()
    mock_http.post.return_value = mock_response

    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings()), \
        patch("app.adapters.vertex_ai_client.google.auth.default", return_value=(mock_credentials, None)), \
        patch("app.adapters.vertex_ai_client.Request"), \
        patch("app.adapters.vertex_ai_client.httpx.Client", return_value=mock_http):
        client = _fresh_client()
        status = client.check_operation_status(
            operation_id="projects/test-project/locations/us-central1/publishers/google/models/veo-3.1-generate-001/operations/operation-789",
            correlation_id="corr-3",
        )

    assert status["done"] is True
    assert status["status"] == "completed"
    assert status["video_uri"] == "gs://bucket/result.mp4"
    assert mock_http.post.call_args.kwargs["json"] == {
        "operationName": "projects/test-project/locations/us-central1/publishers/google/models/veo-3.1-generate-001/operations/operation-789"
    }


def test_submit_requires_vertex_config_enabled():
    with patch("app.adapters.vertex_ai_client.VertexSettings", return_value=_settings(enabled=False)):
        client = _fresh_client()
        with pytest.raises(ValidationError):
            client.submit_text_video(
                prompt="No config.",
                correlation_id="corr-4",
                aspect_ratio="16:9",
                duration_seconds=8,
            )


def test_vertex_client_loads_vertex_settings_from_shared_env(monkeypatch):
    class FakeVertexSettings:
        vertex_ai_enabled = True
        vertex_ai_project_id = "shared-project"
        vertex_ai_location = "europe-west4"

    monkeypatch.setattr(vertex_module, "VertexSettings", lambda: FakeVertexSettings())
    client = _fresh_client()
    assert client._settings.vertex_ai_project_id == "shared-project"
    assert client._settings.vertex_ai_location == "europe-west4"


def test_vertex_video_identity_lock_accepts_required_principal():
    client = object.__new__(VertexAIClient)
    client._settings = SimpleNamespace(
        vertex_required_principal_email="sarahlippe8@gmail.com"
    )
    client._credential_principal_verified = False
    response = MagicMock()
    response.json.return_value = {"email": "sarahlippe8@gmail.com"}
    response.raise_for_status.return_value = None
    client._http_client = MagicMock()
    client._http_client.get.return_value = response

    client._verify_required_principal(SimpleNamespace(token="secret-token"))

    assert client._credential_principal_verified is True


def test_vertex_video_identity_lock_rejects_any_other_principal():
    client = object.__new__(VertexAIClient)
    client._settings = SimpleNamespace(
        vertex_required_principal_email="sarahlippe8@gmail.com"
    )
    client._credential_principal_verified = False
    response = MagicMock()
    response.json.return_value = {"email": "someone-else@example.com"}
    response.raise_for_status.return_value = None
    client._http_client = MagicMock()
    client._http_client.get.return_value = response

    with pytest.raises(ValidationError, match="does not match"):
        client._verify_required_principal(SimpleNamespace(token="secret-token"))

    assert client._credential_principal_verified is False


def test_vertex_gemini_client_singleton_is_thread_safe(monkeypatch):
    import app.adapters.vertex_gemini_client as gemini_module

    class FakeSettings:
        vertex_ai_enabled = True
        vertex_ai_project_id = "test-project"
        vertex_ai_location = "us-central1"
        vertex_gemini_model = "gemini-2.5-flash"
        vertex_gemini_image_model = "gemini-2.5-flash-image"

    monkeypatch.setattr(gemini_module, "get_settings", lambda: FakeSettings())
    monkeypatch.setattr(gemini_module.VertexGeminiClient, "_instance", None)
    monkeypatch.setattr(gemini_module, "_vertex_gemini_client", None)

    with ThreadPoolExecutor(max_workers=8) as pool:
        clients = list(pool.map(lambda _: gemini_module.get_vertex_gemini_client(), range(32)))

    assert len({id(client) for client in clients}) == 1


@pytest.mark.parametrize("status_code", [429, 500, 502, 503, 504])
def test_vertex_gemini_generate_content_retries_transient_http_without_mutating_request(
    monkeypatch,
    status_code,
):
    body = (
        '{"error":{"status":"RESOURCE_EXHAUSTED"}}'
        if status_code == 429
        else "temporary upstream failure"
    )
    responses = [
        _gemini_response(status_code, body=body),
        _gemini_response(200, json_body={"ok": True}),
    ]
    gemini_module, client, mock_http = _gemini_post_client(monkeypatch, responses)
    sleeps = []
    monkeypatch.setattr(gemini_module.time, "sleep", sleeps.append)
    payload = {
        "contents": [{"role": "user", "parts": [{"text": "stable"}]}],
        "generationConfig": {"temperature": 0, "seed": 240712},
    }

    result = client._post_generate_content(
        model="gemini-2.5-flash",
        location="global",
        payload=payload,
        log_event="test_vertex_gemini",
    )

    assert result == {"ok": True}
    assert sleeps == [0.5]
    assert mock_http.post.call_count == 2
    for call in mock_http.post.call_args_list:
        assert call.args == ("https://vertex.test/generateContent",)
        assert call.kwargs == {
            "headers": {
                "Authorization": "Bearer stable-token",
                "Content-Type": "application/json",
            },
            "json": payload,
        }
        assert call.kwargs["json"] is payload


@pytest.mark.parametrize(
    ("retry_after", "expected_sleep"),
    [("3", 3.0), ("999", 8.0)],
)
def test_vertex_gemini_generate_content_respects_capped_retry_after(
    monkeypatch,
    retry_after,
    expected_sleep,
):
    responses = [
        _gemini_response(
            429,
            body='{"error":{"status":"RESOURCE_EXHAUSTED"}}',
            retry_after=retry_after,
        ),
        _gemini_response(200, json_body={"ok": True}),
    ]
    gemini_module, client, _mock_http = _gemini_post_client(monkeypatch, responses)
    sleeps = []
    monkeypatch.setattr(gemini_module.time, "sleep", sleeps.append)

    client._post_generate_content(
        model="gemini-2.5-flash",
        location="global",
        payload={"contents": []},
        log_event="test_vertex_gemini",
    )

    assert sleeps == [expected_sleep]


def test_vertex_gemini_generate_content_allows_retry_owner_to_disable_nested_retries(
    monkeypatch,
):
    gemini_module, client, mock_http = _gemini_post_client(
        monkeypatch,
        [
            _gemini_response(
                429,
                body='{"error":{"status":"RESOURCE_EXHAUSTED"}}',
            )
        ],
    )
    sleeps = []
    monkeypatch.setattr(gemini_module.time, "sleep", sleeps.append)

    with pytest.raises(ThirdPartyError) as exc_info:
        client._post_generate_content(
            model="gemini-3.1-flash-image",
            location="global",
            payload={"contents": []},
            log_event="test_vertex_gemini",
            max_attempts=1,
        )

    assert mock_http.post.call_count == 1
    assert sleeps == []
    assert exc_info.value.details["attempts"] == 1


def test_deadline_timeouts_allocate_one_total_budget_across_http_phases():
    from app.adapters.llm_client import _gemini_total_budget_timeout
    from app.adapters.vertex_gemini_client import (
        _vertex_capacity_budget_seconds,
        _vertex_http_timeout,
    )

    vertex_timeout = _vertex_http_timeout(45.0)
    assert (
        _vertex_capacity_budget_seconds(45.0)
        + vertex_timeout.connect
        + vertex_timeout.write
        + vertex_timeout.read
        + vertex_timeout.pool
        <= 45.0
    )
    api_timeout = _gemini_total_budget_timeout(45.0)
    assert (
        api_timeout.connect
        + api_timeout.write
        + api_timeout.read
        + api_timeout.pool
        <= 45.0
    )


def test_vertex_deadline_cancels_a_trickling_request_by_wall_clock(monkeypatch):
    import asyncio
    import time

    import httpx
    from app.adapters import vertex_gemini_client as module

    class SlowClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            await asyncio.sleep(1)

    monkeypatch.setattr(module.httpx, "AsyncClient", lambda **_kwargs: SlowClient())
    started = time.monotonic()
    with pytest.raises(httpx.TimeoutException, match="absolute deadline"):
        module._vertex_post_with_deadline(
            url="https://vertex.invalid/generate",
            headers={},
            payload={},
            timeout_seconds=0.02,
        )
    assert time.monotonic() - started < 0.5


def test_vertex_deadline_bounds_a_slow_credential_refresh():
    import threading
    import time

    import httpx
    from app.adapters import vertex_gemini_client as module

    class SlowCredentials:
        token = None
        expired = True
        quota_project_id = "test-project"

        def refresh(self, _request):
            time.sleep(0.2)
            self.token = "late-token"
            self.expired = False

    client = object.__new__(module.VertexGeminiClient)
    client._credentials = SlowCredentials()
    client._credentials_lock = threading.Lock()
    client._settings = SimpleNamespace(vertex_ai_project_id="test-project")

    started = time.monotonic()
    with pytest.raises(httpx.TimeoutException, match="credential refresh"):
        client._build_headers(
            include_json=True,
            deadline_at=time.monotonic() + 0.02,
        )
    assert time.monotonic() - started < 0.1


def test_gemini_api_deadline_cancels_a_trickling_request_by_wall_clock(
    monkeypatch,
):
    import asyncio
    import time

    import httpx
    from app.adapters import llm_client as module

    class SlowClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            await asyncio.sleep(1)

    monkeypatch.setattr(module.httpx, "AsyncClient", lambda **_kwargs: SlowClient())
    started = time.monotonic()
    with pytest.raises(httpx.TimeoutException, match="absolute deadline"):
        module._gemini_api_post_with_deadline(
            url="https://gemini.invalid/generate",
            params={},
            payload={},
            timeout_seconds=0.02,
        )
    assert time.monotonic() - started < 0.5


def test_vertex_gemini_generate_content_fails_non_transient_4xx_without_retry(
    monkeypatch,
):
    gemini_module, client, mock_http = _gemini_post_client(
        monkeypatch,
        [_gemini_response(400, body="invalid request")],
    )
    sleeps = []
    monkeypatch.setattr(gemini_module.time, "sleep", sleeps.append)

    with pytest.raises(ThirdPartyError) as exc_info:
        client._post_generate_content(
            model="gemini-2.5-flash",
            location="global",
            payload={"contents": []},
            log_event="test_vertex_gemini",
        )

    assert mock_http.post.call_count == 1
    assert sleeps == []
    assert exc_info.value.details["status_code"] == 400


def test_vertex_gemini_generate_content_reports_exhausted_http_retry_attempts(
    monkeypatch,
):
    responses = [
        _gemini_response(503, body=f"temporary failure {attempt}")
        for attempt in range(1, 5)
    ]
    gemini_module, client, mock_http = _gemini_post_client(monkeypatch, responses)
    sleeps = []
    monkeypatch.setattr(gemini_module.time, "sleep", sleeps.append)

    with pytest.raises(ThirdPartyError) as exc_info:
        client._post_generate_content(
            model="gemini-2.5-flash",
            location="global",
            payload={"contents": []},
            log_event="test_vertex_gemini",
        )

    assert mock_http.post.call_count == 4
    assert sleeps == [0.5, 1.0, 2.0]
    assert exc_info.value.details["attempts"] == 4
    assert exc_info.value.details["status_code"] == 503
    assert exc_info.value.details["body"] == "temporary failure 4"


def test_generate_grounded_research_returns_text_and_chunks(monkeypatch):
    """Grounded research must surface groundingMetadata so callers can resolve redirects."""
    from app.adapters.vertex_gemini_client import VertexGeminiClient

    fake_response_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": (
                                "Forschungsdossier: Test\n\n"
                                "Quelle: https://vertexaisearch.cloud.google.com/"
                                "grounding-api-redirect/AAA"
                            )
                        }
                    ]
                },
                "groundingMetadata": {
                    "groundingChunks": [
                        {
                            "web": {
                                "uri": "https://vertexaisearch.cloud.google.com/"
                                       "grounding-api-redirect/AAA",
                                "title": "Tagesschau",
                            }
                        },
                        {
                            "web": {
                                "uri": "https://vertexaisearch.cloud.google.com/"
                                       "grounding-api-redirect/BBB",
                                "title": "BMAS",
                            }
                        },
                    ]
                },
            }
        ]
    }

    class _FakeResponse:
        status_code = 200

        def json(self):
            return fake_response_payload

        @property
        def text(self):
            return ""

    class _FakeHttpClient:
        def post(self, *args, **kwargs):
            return _FakeResponse()

    client = VertexGeminiClient()
    client._initialized = True
    client._http_client = _FakeHttpClient()
    monkeypatch.setattr(client, "_ensure_configured", lambda: None)
    monkeypatch.setattr(
        client,
        "_build_headers",
        lambda include_json=False, deadline_at=None: {},
    )

    result = client.generate_grounded_research(prompt="topic")

    assert isinstance(result, dict)
    assert result["text"].startswith("Forschungsdossier:")
    assert len(result["grounding_chunks"]) == 2
    assert result["grounding_chunks"][0] == {
        "uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AAA",
        "title": "Tagesschau",
    }
    assert result["grounding_chunks"][1] == {
        "uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/BBB",
        "title": "BMAS",
    }


def test_vertex_gemini_text_generation_preserves_ordered_input_images(monkeypatch):
    import base64

    from app.adapters.vertex_gemini_client import VertexGeminiClient

    captured = {}
    client = VertexGeminiClient()

    def _fake_post_generate_content(**kwargs):
        captured.update(kwargs)
        return {
            "candidates": [
                {"content": {"parts": [{"text": "accepted"}]}}
            ]
        }

    monkeypatch.setattr(client, "_post_generate_content", _fake_post_generate_content)

    assert client.generate_text(
        prompt="Compare Image 1 with Image 2.",
        timeout_seconds=45,
        provider_max_attempts=1,
        input_images=[
            {"mime_type": "image/png", "image_bytes": b"approved-master"},
            {"mime_type": "image/jpeg", "image_bytes": b"contact-sheet"},
        ],
    ) == "accepted"

    assert captured["timeout_seconds"] == 45
    assert captured["max_attempts"] == 1

    assert captured["payload"]["contents"][0]["parts"] == [
        {"text": "Compare Image 1 with Image 2."},
        {
            "inlineData": {
                "mimeType": "image/png",
                "data": base64.b64encode(b"approved-master").decode("ascii"),
            }
        },
        {
            "inlineData": {
                "mimeType": "image/jpeg",
                "data": base64.b64encode(b"contact-sheet").decode("ascii"),
            }
        },
    ]


def test_vertex_gemini_text_generation_accepts_global_location_override(monkeypatch):
    from app.adapters.vertex_gemini_client import VertexGeminiClient

    captured = {}
    client = VertexGeminiClient()

    def _fake_post_generate_content(**kwargs):
        captured.update(kwargs)
        return {"candidates": [{"content": {"parts": [{"text": "accepted"}]}}]}

    monkeypatch.setattr(client, "_post_generate_content", _fake_post_generate_content)

    assert client.generate_text(
        prompt="Check identity.",
        model="gemini-2.5-flash",
        location="global",
    ) == "accepted"
    assert captured["location"] == "global"


def test_vertex_gemini_text_generation_preserves_ordered_input_media(monkeypatch):
    import base64

    from app.adapters.vertex_gemini_client import VertexGeminiClient

    captured = {}
    client = VertexGeminiClient()

    def _fake_post_generate_content(**kwargs):
        captured.update(kwargs)
        return {"candidates": [{"content": {"parts": [{"text": "consistent"}]}}]}

    monkeypatch.setattr(client, "_post_generate_content", _fake_post_generate_content)

    assert client.generate_text(
        prompt="Compare the four audio clips in take order.",
        input_media=[
            {"mime_type": "audio/mpeg", "media_bytes": b"take-zero"},
            {"mime_type": "audio/wav", "media_bytes": b"take-one"},
        ],
    ) == "consistent"

    assert captured["payload"]["contents"][0]["parts"] == [
        {"text": "Compare the four audio clips in take order."},
        {
            "inlineData": {
                "mimeType": "audio/mpeg",
                "data": base64.b64encode(b"take-zero").decode("ascii"),
            }
        },
        {
            "inlineData": {
                "mimeType": "audio/wav",
                "data": base64.b64encode(b"take-one").decode("ascii"),
            }
        },
    ]


@pytest.mark.parametrize(
    "invalid_media",
    [
        {"mime_type": "image/png", "media_bytes": b"not-audio"},
        {"mime_type": "audio/mpeg", "media_bytes": b""},
    ],
)
def test_vertex_gemini_text_generation_rejects_invalid_input_media(invalid_media):
    from app.adapters.vertex_gemini_client import VertexGeminiClient

    with pytest.raises(ValidationError, match="input media"):
        VertexGeminiClient().generate_text(
            prompt="Compare the supplied audio clips.",
            input_media=[invalid_media],
        )


def test_vertex_gemini_text_generation_rejects_oversized_inline_media():
    from app.adapters.vertex_gemini_client import VertexGeminiClient

    with pytest.raises(ValidationError, match="inline media.*size"):
        VertexGeminiClient().generate_text(
            prompt="Compare the supplied audio clips.",
            input_media=[
                {"mime_type": "audio/wav", "media_bytes": b"x" * (12 * 1024 * 1024 + 1)}
            ],
        )


@pytest.mark.parametrize(
    "invalid_image",
    [
        {"mime_type": "application/octet-stream", "image_bytes": b"master"},
        {"mime_type": "image/png", "image_bytes": b""},
    ],
)
def test_vertex_gemini_text_generation_rejects_invalid_input_images(invalid_image):
    from app.adapters.vertex_gemini_client import VertexGeminiClient

    with pytest.raises(ValidationError, match="input images"):
        VertexGeminiClient().generate_text(
            prompt="Compare Image 1 with Image 2.",
            input_images=[invalid_image],
        )


def test_vertex_gemini_image_generation_preserves_ordered_reference_images(monkeypatch):
    import base64

    from app.adapters.vertex_gemini_client import VertexGeminiClient
    captured = {}
    client = VertexGeminiClient()

    def _fake_post_generate_content(**kwargs):
        captured.update(kwargs)
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "image/png",
                                    "data": base64.b64encode(b"output").decode("ascii"),
                                }
                            }
                        ]
                    }
                }
            ]
        }

    monkeypatch.setattr(client, "_post_generate_content", _fake_post_generate_content)

    client.generate_image(
        prompt="Compose the actor in the room.",
        model="gemini-3.1-flash-image",
        aspect_ratio="9:16",
        input_images=[
            {"mime_type": "image/png", "image_bytes": b"actor-front"},
            {"mime_type": "image/jpeg", "image_bytes": b"actor-three-quarter"},
            {"mime_type": "image/png", "image_bytes": b"location"},
        ],
    )

    parts = captured["payload"]["contents"][0]["parts"]
    assert "systemInstruction" not in captured["payload"]
    assert parts == [
        {"text": "Compose the actor in the room."},
        {
            "inlineData": {
                "mimeType": "image/png",
                "data": base64.b64encode(b"actor-front").decode("ascii"),
            }
        },
        {
            "inlineData": {
                "mimeType": "image/jpeg",
                "data": base64.b64encode(b"actor-three-quarter").decode("ascii"),
            }
        },
        {
            "inlineData": {
                "mimeType": "image/png",
                "data": base64.b64encode(b"location").decode("ascii"),
            }
        },
    ]


def test_vertex_gemini_multi_image_generation_extracts_every_image_part(monkeypatch):
    import base64

    from app.adapters.vertex_gemini_client import VertexGeminiClient

    captured = {}
    client = VertexGeminiClient()

    def _fake_post_generate_content(**kwargs):
        captured.update(kwargs)
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "first"},
                            {
                                "inlineData": {
                                    "mimeType": "image/png",
                                    "data": base64.b64encode(b"one").decode("ascii"),
                                }
                            },
                            {
                                "inlineData": {
                                    "mimeType": "image/jpeg",
                                    "data": base64.b64encode(b"two").decode("ascii"),
                                }
                            },
                            {
                                "inlineData": {
                                    "mimeType": "image/webp",
                                    "data": base64.b64encode(b"three").decode("ascii"),
                                }
                            },
                        ]
                    }
                }
            ]
        }

    monkeypatch.setattr(client, "_post_generate_content", _fake_post_generate_content)

    result = client.generate_images(
        prompt="Return three separate images.",
        model="gemini-3.1-flash-image",
        aspect_ratio="9:16",
        image_size="2K",
        provider_max_attempts=1,
    )

    assert result["images"] == [
        {"image_bytes": b"one", "mime_type": "image/png"},
        {"image_bytes": b"two", "mime_type": "image/jpeg"},
        {"image_bytes": b"three", "mime_type": "image/webp"},
    ]
    assert captured["max_attempts"] == 1
    assert captured["payload"]["generationConfig"] == {
        "responseModalities": ["IMAGE"],
        "imageConfig": {"aspectRatio": "9:16", "imageSize": "2K"},
    }


def test_llm_vertex_text_route_forwards_ordered_input_images(monkeypatch):
    from app.adapters.llm_client import LLMClient

    ordered_inputs = [
        {"mime_type": "image/png", "image_bytes": b"approved-master"},
        {"mime_type": "image/jpeg", "image_bytes": b"contact-sheet"},
    ]
    vertex_client = MagicMock()
    vertex_client.generate_text.return_value = "accepted"
    monkeypatch.setattr("app.adapters.llm_client.get_vertex_gemini_client", lambda: vertex_client)

    client = LLMClient()
    client.gemini_provider = "vertex"

    assert client.generate_gemini_text(
        prompt="Compare Image 1 with Image 2.",
        model="gemini-2.5-flash",
        temperature=0,
        input_images=ordered_inputs,
    ) == "accepted"
    vertex_client.generate_text.assert_called_once_with(
        prompt="Compare Image 1 with Image 2.",
        system_prompt=None,
        model="gemini-2.5-flash",
        max_tokens=None,
        temperature=0,
        thinking_budget=None,
        input_images=ordered_inputs,
    )


def test_llm_vertex_text_route_forwards_ordered_input_media(monkeypatch):
    from app.adapters.llm_client import LLMClient

    ordered_inputs = [
        {"mime_type": "audio/mpeg", "media_bytes": b"take-zero"},
        {"mime_type": "audio/mpeg", "media_bytes": b"take-one"},
    ]
    vertex_client = MagicMock()
    vertex_client.generate_text.return_value = "consistent"
    monkeypatch.setattr("app.adapters.llm_client.get_vertex_gemini_client", lambda: vertex_client)

    client = LLMClient()
    client.gemini_provider = "vertex"

    assert client.generate_gemini_text(
        prompt="Compare the supplied audio clips.",
        model="gemini-2.5-flash",
        temperature=0,
        input_media=ordered_inputs,
    ) == "consistent"
    vertex_client.generate_text.assert_called_once_with(
        prompt="Compare the supplied audio clips.",
        system_prompt=None,
        model="gemini-2.5-flash",
        max_tokens=None,
        temperature=0,
        thinking_budget=None,
        input_images=None,
        input_media=ordered_inputs,
    )


def test_llm_gemini_api_text_route_builds_ordered_input_media_payload():
    import base64

    from app.adapters.llm_client import LLMClient

    client = LLMClient()
    client.gemini_provider = "gemini_api"
    client.gemini_api_fallback_enabled = True
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "consistent"}]}}]
    }
    client.gemini_http_client.post = MagicMock(return_value=response)

    assert client.generate_gemini_text(
        prompt="Compare the supplied audio clips.",
        input_media=[
            {"mime_type": "audio/wav", "media_bytes": b"take-zero"},
            {"mime_type": "audio/wav", "media_bytes": b"take-one"},
        ],
    ) == "consistent"

    parts = client.gemini_http_client.post.call_args.kwargs["json"]["contents"][0]["parts"]
    assert parts == [
        {"text": "Compare the supplied audio clips."},
        {
            "inlineData": {
                "mimeType": "audio/wav",
                "data": base64.b64encode(b"take-zero").decode("ascii"),
            }
        },
        {
            "inlineData": {
                "mimeType": "audio/wav",
                "data": base64.b64encode(b"take-one").decode("ascii"),
            }
        },
    ]


def test_llm_vertex_image_route_forwards_ordered_input_images(monkeypatch):
    from app.adapters.llm_client import LLMClient
    ordered_inputs = [
        {"mime_type": "image/png", "image_bytes": b"actor-front"},
        {"mime_type": "image/jpeg", "image_bytes": b"actor-three-quarter"},
        {"mime_type": "image/png", "image_bytes": b"location"},
    ]
    vertex_client = MagicMock()
    vertex_client.generate_image.return_value = {
        "image_bytes": b"output",
        "mime_type": "image/png",
        "model": "gemini-3.1-flash-image",
    }
    monkeypatch.setattr("app.adapters.llm_client.get_vertex_gemini_client", lambda: vertex_client)

    client = LLMClient()
    client.gemini_provider = "vertex"
    result = client.generate_gemini_image(
        prompt="Compose the actor in the room.",
        model="gemini-3.1-flash-image",
        aspect_ratio="9:16",
        image_size="2K",
        input_images=ordered_inputs,
        provider_max_attempts=None,
        provider_timeout_seconds=None,
    )

    assert result["model"] == "gemini-3.1-flash-image"
    vertex_client.generate_image.assert_called_once_with(
        prompt="Compose the actor in the room.",
        system_prompt=None,
        model="gemini-3.1-flash-image",
        max_tokens=None,
        temperature=None,
        aspect_ratio="9:16",
        image_size="2K",
        input_images=ordered_inputs,
        provider_max_attempts=None,
        provider_timeout_seconds=None,
    )


def test_llm_vertex_multi_image_route_uses_one_provider_request(monkeypatch):
    from app.adapters.llm_client import LLMClient

    vertex_client = MagicMock()
    vertex_client.generate_images.return_value = {
        "images": [
            {"image_bytes": b"one", "mime_type": "image/png"},
            {"image_bytes": b"two", "mime_type": "image/png"},
            {"image_bytes": b"three", "mime_type": "image/png"},
        ],
        "model": "gemini-3.1-flash-image",
    }
    monkeypatch.setattr(
        "app.adapters.llm_client.get_vertex_gemini_client",
        lambda: vertex_client,
    )
    client = LLMClient()
    client.gemini_provider = "vertex"

    result = client.generate_gemini_images(
        prompt="Return three separate images.",
        model="gemini-3.1-flash-image",
        aspect_ratio="9:16",
        image_size="2K",
        provider_max_attempts=1,
    )

    assert len(result["images"]) == 3
    vertex_client.generate_images.assert_called_once_with(
        prompt="Return three separate images.",
        system_prompt=None,
        model="gemini-3.1-flash-image",
        max_tokens=None,
        temperature=None,
        aspect_ratio="9:16",
        image_size="2K",
        input_images=None,
        provider_max_attempts=1,
    )


def _video_submit_client(monkeypatch, responses):
    client = object.__new__(VertexAIClient)
    client._http_client = MagicMock()
    client._http_client.post.side_effect = responses
    monkeypatch.setattr(client, "_build_submit_url", lambda _model: "https://vertex.test/submit")
    monkeypatch.setattr(client, "_build_headers", lambda **_kw: {})
    return client


def _video_response(status, retry_after=None):
    return httpx.Response(
        status,
        headers={"Retry-After": retry_after} if retry_after else {},
        json={"name": "accepted-operation"} if status == 200 else {"error": "rejected"},
        request=httpx.Request("POST", "https://vertex.test/submit"),
    )


def test_video_submit_recovers_explicit_429_with_shared_cooldown(monkeypatch):
    clock = [100.0]
    sleeps = []
    monkeypatch.setattr(vertex_module.time, "monotonic", lambda: clock[0])
    def sleep(delay):
        sleeps.append(delay)
        clock[0] += delay
    monkeypatch.setattr(vertex_module.time, "sleep", sleep)
    monkeypatch.setattr(vertex_module.random, "uniform", lambda *_a: 0.0)
    client = _video_submit_client(monkeypatch, [_video_response(429, "7"), _video_response(200)])
    result = client._submit_to_vertex(model_name="veo-test", payload={}, correlation_id="test")
    assert result["operation_id"] == "accepted-operation"
    assert client._http_client.post.call_count == 2
    assert sleeps == [7.0]


@pytest.mark.parametrize("status", [400, 401, 403, 500, 502, 503, 504])
def test_video_submit_does_not_retry_permanent_or_ambiguous_http_failures(monkeypatch, status):
    client = _video_submit_client(monkeypatch, [_video_response(status)])
    with pytest.raises(httpx.HTTPStatusError):
        client._submit_to_vertex(model_name="veo-test", payload={}, correlation_id="test")
    assert client._http_client.post.call_count == 1


def test_video_submit_does_not_retry_ambiguous_transport_failure(monkeypatch):
    client = _video_submit_client(monkeypatch, [httpx.ReadTimeout("response lost")])
    with pytest.raises(httpx.ReadTimeout):
        client._submit_to_vertex(model_name="veo-test", payload={}, correlation_id="test")
    assert client._http_client.post.call_count == 1


def test_video_submit_rate_limit_retry_is_bounded(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(vertex_module.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(vertex_module.time, "sleep", lambda delay: clock.__setitem__(0, clock[0]+delay))
    monkeypatch.setattr(vertex_module.random, "uniform", lambda *_a: 0.0)
    client = _video_submit_client(monkeypatch, [_video_response(429)] * 4)
    with pytest.raises(httpx.HTTPStatusError):
        client._submit_to_vertex(model_name="veo-test", payload={}, correlation_id="test")
    assert client._http_client.post.call_count == 4
    assert clock[0] == 114.0


def test_video_submit_does_not_shorten_long_provider_retry_after(monkeypatch):
    sleeps = []
    monkeypatch.setattr(vertex_module.time, "sleep", sleeps.append)
    client = _video_submit_client(monkeypatch, [_video_response(429, "120")])
    with pytest.raises(httpx.HTTPStatusError):
        client._submit_to_vertex(model_name="veo-test", payload={}, correlation_id="test")
    assert client._http_client.post.call_count == 1
    assert sleeps == []


def test_video_submit_long_cooldown_rejects_followup_without_parking_worker(monkeypatch):
    sleeps = []
    monkeypatch.setattr(vertex_module.time, "sleep", sleeps.append)
    client = _video_submit_client(monkeypatch, [_video_response(429, "120")])
    for _ in range(2):
        with pytest.raises(httpx.HTTPStatusError):
            client._submit_to_vertex(model_name="veo-test", payload={}, correlation_id="test")
    assert client._http_client.post.call_count == 1
    assert sleeps == []


def test_concurrent_video_submits_are_paced_without_serializing_provider_operations(monkeypatch):
    import time
    import threading
    starts = []
    barrier = threading.Barrier(3)
    monkeypatch.setattr(vertex_module, "_VEO_SUBMIT_INTERVAL_SECONDS", 0.02)
    client = _video_submit_client(monkeypatch, [])
    def post(*_args, **_kwargs):
        starts.append(time.monotonic())
        return _video_response(200)
    client._http_client.post.side_effect = post
    def submit(index):
        barrier.wait(timeout=2)
        return client._submit_to_vertex(model_name="veo-test", payload={}, correlation_id=str(index))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(submit, range(3)))
    assert len(results) == 3
    assert all(result["operation_id"] for result in results)
    assert all(b - a >= 0.019 for a, b in zip(starts, starts[1:]))


@pytest.mark.parametrize('retry_after', ['90', 'Wed, 01 Jan 2031 00:00:00 GMT'])
def test_vertex_image_error_preserves_server_cooldown_for_outer_retry(monkeypatch, retry_after):
    module, client, http = _gemini_post_client(monkeypatch, [
        _gemini_response(429, body='capacity', retry_after=retry_after),
    ])
    with pytest.raises(ThirdPartyError) as raised:
        client._post_generate_content(model='image-model', location='global', payload={}, log_event='test_image', max_attempts=1)
    assert raised.value.details['status_code'] == 429
    assert raised.value.details['retry_after_seconds'] >= 90
    assert http.post.call_count == 1


@pytest.mark.parametrize('retry_after', ['invalid', '-1', 'NaN', 'Infinity', ''])
def test_vertex_server_cooldown_rejects_invalid_values(retry_after):
    from app.adapters.vertex_gemini_client import _vertex_retry_after_seconds
    assert _vertex_retry_after_seconds(_gemini_response(429, retry_after=retry_after)) is None


@pytest.mark.parametrize("method_name", ["generate_image", "generate_images"])
@pytest.mark.parametrize(
    ("model", "expected_location", "expected_temperature"),
    [
        ("gemini-nano-banana-2.1", "global", None),
        ("gemini-3.1-flash-image", "europe-west4", 0.7),
    ],
)
def test_vertex_image_model_capabilities_preserve_reference_and_retry_contract(
    monkeypatch, method_name, model, expected_location, expected_temperature
):
    import base64

    from app.adapters.vertex_gemini_client import VertexGeminiClient

    client = object.__new__(VertexGeminiClient)
    client._settings = SimpleNamespace(
        vertex_gemini_image_model="gemini-2.5-flash-image",
        vertex_gemini_image_location="europe-west4",
        vertex_ai_location="us-central1",
    )
    captured = {}

    def fake_post(**kwargs):
        captured.update(kwargs)
        return {"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": "image/png", "data": base64.b64encode(b"output").decode("ascii")
        }}]}}]}

    monkeypatch.setattr(client, "_post_generate_content", fake_post)
    getattr(client, method_name)(
        prompt="Preserve the supplied frame.",
        model=model,
        temperature=0.7,
        aspect_ratio="9:16",
        image_size="2K",
        provider_max_attempts=1,
        input_images=[
            {"mime_type": "image/png", "image_bytes": b"front"},
            {"mime_type": "image/jpeg", "image_bytes": b"support"},
        ],
    )

    assert captured["model"] == model
    assert captured["location"] == expected_location
    assert captured["max_attempts"] == 1
    config = captured["payload"]["generationConfig"]
    if expected_temperature is None:
        assert "temperature" not in config
    else:
        assert config["temperature"] == expected_temperature
    assert config["imageConfig"] == {"aspectRatio": "9:16", "imageSize": "2K"}
    assert [part["inlineData"]["data"] for part in captured["payload"]["contents"][0]["parts"][1:]] == [
        base64.b64encode(b"front").decode("ascii"),
        base64.b64encode(b"support").decode("ascii"),
    ]


@pytest.mark.parametrize("method", ["text", "json"])
@pytest.mark.parametrize("text_location,expected", [("global", "global"), ("", "us-central1")])
def test_gemini_region_setting_keeps_video_region_independent(monkeypatch, method, text_location, expected):
    from app.adapters.vertex_gemini_client import VertexGeminiClient

    client = VertexGeminiClient()
    monkeypatch.setattr(client, "_settings", SimpleNamespace(
        vertex_gemini_model="gemini-3.8-flash",
        vertex_gemini_location=text_location,
        vertex_ai_location="us-central1",
    ))
    captured = {}

    def fake_post(**kwargs):
        captured.update(kwargs)
        return {"candidates": [{"content": {"parts": [{"text": '{"ok":true}'}]}}]}

    monkeypatch.setattr(client, "_post_generate_content", fake_post)
    if method == "text":
        assert client.generate_text(prompt="test") == '{"ok":true}'
    else:
        assert client.generate_json(prompt="test", json_schema={"type": "object"}) == {"ok": True}
    assert captured["location"] == expected
    assert client._settings.vertex_ai_location == "us-central1"


def test_explicit_gemini_region_overrides_configured_text_region(monkeypatch):
    from app.adapters.vertex_gemini_client import VertexGeminiClient

    client = VertexGeminiClient()
    monkeypatch.setattr(client, "_settings", SimpleNamespace(
        vertex_gemini_model="test-model", vertex_gemini_location="global", vertex_ai_location="us-central1",
    ))
    captured = {}
    def fake_post(**kwargs):
        captured.update(kwargs)
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
    monkeypatch.setattr(client, "_post_generate_content", fake_post)
    assert client.generate_text(prompt="test", location="europe-west4") == "ok"
    assert captured["location"] == "europe-west4"
