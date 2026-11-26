import pytest
import tempfile
import os
import io
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock
from app.adapters.deepgram_client import Word, WordLevelTranscript
from app.adapters.caption_renderer import (
    group_words_into_phrases,
    burn_captions,
    CaptionRendererError,
    _fit_caption_layout,
    _fit_transcript_to_video_duration,
    _render_caption_frame,
)
from PIL import Image, ImageDraw


class TestPhraseGrouping:
    def test_groups_into_chunks(self):
        words = [
            Word("Mach", 0.0, 0.3),
            Word("diesen", 0.35, 0.6),
            Word("Fehler", 0.65, 1.0),
            Word("bei", 1.05, 1.2),
            Word("diesem", 1.25, 1.5),
            Word("Thema", 1.55, 1.9),
            Word("nicht", 1.95, 2.2),
        ]
        phrases = group_words_into_phrases(words, max_words=3)
        assert len(phrases) == 3
        assert phrases[0]["text"] == "Mach diesen Fehler"
        assert phrases[0]["start"] == 0.0
        assert phrases[0]["end"] == 1.0
        assert phrases[1]["text"] == "bei diesem Thema"
        assert phrases[2]["text"] == "nicht"

    def test_empty_words(self):
        phrases = group_words_into_phrases([], max_words=3)
        assert phrases == []

    def test_single_word(self):
        words = [Word("Hallo", 0.0, 0.5)]
        phrases = group_words_into_phrases(words, max_words=3)
        assert len(phrases) == 1
        assert phrases[0]["text"] == "Hallo"


class TestCaptionFrameRendering:
    def test_fit_caption_layout_keeps_long_german_word_on_one_line_within_width(self):
        img = Image.new("RGBA", (720, 1280), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        _font, resolved_size, text_width, _text_height, outline_range, shadow_offset = _fit_caption_layout(
            draw=draw,
            word_text="PFLEGESCHULUNGEN",
            video_width=720,
            base_font_size=72,
        )
        assert resolved_size <= 72
        padded_width = text_width + (outline_range * 2) + shadow_offset
        assert padded_width <= int(720 * 0.9)

    def test_render_produces_rgba_image(self):
        words = [Word("Hallo", 0.0, 0.5), Word("Welt", 0.6, 1.0)]
        img = _render_caption_frame(
            text="Hallo Welt",
            highlight_index=0,
            words=words,
            video_width=1080,
            video_height=1920,
            font_size=70,
        )
        assert img.mode == "RGBA"
        assert img.size == (1080, 1920)

    def test_render_different_highlights(self):
        words = [Word("A", 0.0, 0.3), Word("B", 0.4, 0.6)]
        img0 = _render_caption_frame("A B", 0, words, 1080, 1920, 70)
        img1 = _render_caption_frame("A B", 1, words, 1080, 1920, 70)
        # Different highlight index should produce different images
        assert img0.tobytes() != img1.tobytes()


class TestCaptionTiming:
    def test_fit_transcript_to_video_duration_compresses_overlong_schedule(self):
        transcript = WordLevelTranscript(
            words=[
                Word("Das", 0.0, 1.0),
                Word("passt", 7.8, 8.4),
                Word("wirklich", 8.4, 8.9),
            ],
            full_text="Das passt wirklich",
        )
        fitted = _fit_transcript_to_video_duration(
            transcript,
            video_duration_seconds=8.0,
            fps=25.0,
        )
        assert fitted.words[-1].end <= 8.0
        assert fitted.words[-1].end == pytest.approx(7.96)
        assert fitted.words[1].start < 7.8

    def test_fit_transcript_to_video_duration_leaves_valid_schedule_unchanged(self):
        transcript = WordLevelTranscript(
            words=[Word("Passt", 0.2, 1.0)],
            full_text="Passt",
        )
        fitted = _fit_transcript_to_video_duration(
            transcript,
            video_duration_seconds=8.0,
            fps=25.0,
        )
        assert fitted is transcript


class TestBurnCaptions:
    @patch("app.adapters.caption_renderer.subprocess.run")
    @patch("app.adapters.caption_renderer._get_video_duration", return_value=8.0)
    @patch("app.adapters.caption_renderer._get_video_fps", return_value=30.0)
    @patch("app.adapters.caption_renderer._get_video_dimensions", return_value=(1080, 1920))
    def test_burn_success(self, mock_dims, mock_fps, mock_duration, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stderr="")
        transcript = WordLevelTranscript(words=[Word("Test", 0.0, 0.5)], full_text="Test")
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            f.write(b"fake_video_data")
            input_path = f.name
        try:
            output_path = burn_captions(video_path=input_path, transcript=transcript, correlation_id="test_burn")
            assert mock_run.called
            cmd = mock_run.call_args[0][0]
            assert "ffmpeg" in cmd[0]
            assert "-filter_complex" in cmd
            assert "-movflags" in cmd
            assert "+faststart" in cmd
        finally:
            os.unlink(input_path)
            if output_path and os.path.exists(output_path):
                os.unlink(output_path)

    @patch("app.adapters.caption_renderer.subprocess.run")
    @patch("app.adapters.caption_renderer._get_video_duration", return_value=8.0)
    @patch("app.adapters.caption_renderer._get_video_fps", return_value=30.0)
    @patch("app.adapters.caption_renderer._get_video_dimensions", return_value=(1080, 1920))
    def test_burn_ffmpeg_failure_raises(self, mock_dims, mock_fps, mock_duration, mock_run):
        mock_run.return_value = MagicMock(returncode=1, stderr="codec error")
        transcript = WordLevelTranscript(words=[Word("Test", 0.0, 0.5)], full_text="Test")
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            f.write(b"fake")
            input_path = f.name
        try:
            with pytest.raises(CaptionRendererError):
                burn_captions(video_path=input_path, transcript=transcript, correlation_id="test_fail")
        finally:
            os.unlink(input_path)

    @patch("app.adapters.caption_renderer.subprocess.run")
    @patch("app.adapters.caption_renderer._get_video_duration", return_value=8.0)
    @patch("app.adapters.caption_renderer._get_video_fps", return_value=30.0)
    @patch("app.adapters.caption_renderer._get_video_dimensions", return_value=(1080, 1920))
    def test_burn_uses_half_open_overlay_windows_to_avoid_boundary_overlap(self, mock_dims, mock_fps, mock_duration, mock_run):
        timeline = []

        def capture_timeline(cmd, **_kwargs):
            timeline.extend(Path(cmd[cmd.index("-safe") + 3]).read_text().splitlines())
            return MagicMock(returncode=0, stderr="")

        mock_run.side_effect = capture_timeline
        transcript = WordLevelTranscript(
            words=[
                Word("Bleibt", 0.0, 0.5),
                Word("ruhig", 0.5, 0.9),
            ],
            full_text="Bleibt ruhig",
        )
        output_path = None
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as f:
            f.write(b"fake_video_data")
            input_path = f.name
        try:
            output_path = burn_captions(
                video_path=input_path,
                transcript=transcript,
                correlation_id="test_half_open_windows",
            )
            cmd = mock_run.call_args[0][0]
            filter_complex = cmd[cmd.index("-filter_complex") + 1]
            assert cmd.count("-i") == 2
            assert filter_complex.count("overlay=") == 1
            assert timeline == [
                "ffconcat version 1.0",
                "file 'frame_0000.png'", "option framerate 1000", "duration 0.500",
                "file 'frame_0001.png'", "option framerate 1000", "duration 0.400",
                "file 'blank.png'", "option framerate 1000",
            ]
        finally:
            os.unlink(input_path)
            if output_path and os.path.exists(output_path):
                os.unlink(output_path)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required")
def test_real_caption_stream_preserves_fractional_boundaries_colors_and_audio(tmp_path):
    source = tmp_path / "source ' with spaces.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
        "color=c=black:s=320x568:r=25:d=2", "-f", "lavfi", "-i",
        "anullsrc=r=48000:cl=stereo", "-t", "2", "-c:v", "libx264",
        "-c:a", "aac", str(source),
    ], check=True, capture_output=True, timeout=30)
    output = burn_captions(
        video_path=str(source),
        transcript=WordLevelTranscript(
            words=[Word("A", .123, .407), Word("B", .407, 1.111), Word("C", 1.111, 1.4)],
            full_text="A B C",
        ),
        correlation_id="real-caption-boundaries",
    )
    try:
        def caption_pixels(frame_index):
            frame = subprocess.run([
                "ffmpeg", "-v", "error", "-i", output, "-vf",
                f"select=eq(n\\,{frame_index})", "-frames:v", "1",
                "-f", "image2pipe", "-vcodec", "png", "-",
            ], check=True, capture_output=True, timeout=30)
            return list(Image.open(io.BytesIO(frame.stdout)).convert("RGB").getdata())

        # At 25 Hz, .120 is before the first word and .160 is after it.
        assert max(max(pixel) for pixel in caption_pixels(3)) < 15
        assert any(min(pixel) > 200 for pixel in caption_pixels(4))
        assert any(min(pixel) > 200 for pixel in caption_pixels(10))  # .400: A
        assert any(r > 180 and g > 140 and b < 100 for r, g, b in caption_pixels(11))  # .440: B
        assert any(min(pixel) > 200 for pixel in caption_pixels(28))  # 1.120: C
        assert max(max(pixel) for pixel in caption_pixels(35)) < 15  # 1.400: cleared
        assert max(max(pixel) for pixel in caption_pixels(45)) < 15  # no frozen tail
        probe = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", output,
        ]))
        assert float(probe["format"]["duration"]) == pytest.approx(2.0, abs=.04)
        assert [stream["codec_type"] for stream in probe["streams"]] == ["video", "audio"]
        assert probe["streams"][0]["r_frame_rate"] == "25/1"
    finally:
        os.unlink(output)
