import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from core.gemini_live import VictorLiveAgent
from core.media_studio import MediaStudio, get_ffmpeg_binary
from core.autonomous_engine import AutonomousGoalExecutor


class TestAutonomousMediaAndGoals(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = VictorLiveAgent(initialize_client=False)
        self.test_dir = tempfile.mkdtemp(prefix="victor_test_studio_")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_ffmpeg_binary_discovered(self):
        bin_path = get_ffmpeg_binary()
        self.assertTrue(os.path.isfile(bin_path) or bin_path == "ffmpeg")

    def test_synthesize_sfx_whoosh(self):
        wav_path = os.path.join(self.test_dir, "test_whoosh.wav")
        res = MediaStudio.synthesize_sfx("whoosh", output_wav=wav_path)
        self.assertTrue(os.path.exists(res))
        self.assertGreater(os.path.getsize(res), 1000)

    def test_synthesize_sfx_impact(self):
        wav_path = os.path.join(self.test_dir, "test_impact.wav")
        res = MediaStudio.synthesize_sfx("impact", output_wav=wav_path)
        self.assertTrue(os.path.exists(res))
        self.assertGreater(os.path.getsize(res), 1000)

    def test_synthesize_ambient_soundtrack(self):
        wav_path = os.path.join(self.test_dir, "test_soundtrack.wav")
        res = MediaStudio.synthesize_ambient_soundtrack(duration_seconds=2.5, output_wav=wav_path)
        self.assertTrue(os.path.exists(res))
        self.assertGreater(os.path.getsize(res), 10000)

    def test_edit_photo_project_cyberpunk(self):
        out_img = os.path.join(self.test_dir, "graded_cyberpunk.png")
        result = MediaStudio.edit_photo_project(
            image_path="",  # triggers canvas generation
            output_path=out_img,
            operations="auto_enhance,cyberpunk,sharpen,vignette",
            watermark_text="VICTOR // TEST",
        )
        self.assertEqual(result["status"], "success")
        self.assertTrue(os.path.exists(out_img))
        self.assertGreater(os.path.getsize(out_img), 5000)
        self.assertIn("cyberpunk_grade", result["applied_operations"])
        self.assertIn("watermark", result["applied_operations"])

    def test_create_video_project(self):
        out_vid = os.path.join(self.test_dir, "master_cut.mp4")
        result = MediaStudio.create_video_project(
            input_clips=[],  # triggers synthetic motion sequence
            output_path=out_vid,
            target_resolution=(640, 360),
            fps=15,
            add_music=True,
            add_sfx=True,
            transition_duration_seconds=0.3,
        )
        self.assertEqual(result["status"], "success")
        self.assertTrue(os.path.exists(out_vid))
        self.assertGreater(os.path.getsize(out_vid), 5000)
        self.assertEqual(result["resolution"], "640x360")
        self.assertTrue(result["soundtrack_included"])
        self.assertTrue(result["sfx_included"])

    async def test_autonomous_goal_executor_video(self):
        executor = AutonomousGoalExecutor(self.agent)
        subtitles = []
        self.agent.on_subtitle_change = lambda msg: subtitles.append(msg)

        goal = "Victor, could you create a video combining these videos and also add some sound effects and make it the best video?"
        report = await executor.execute(goal)

        self.assertIn("fully assembled, edited, and rendered", report)
        self.assertIn(".mp4", report)
        # Check that subtitles were pushed showing progress across phases
        self.assertTrue(any("Phase 1" in s for s in subtitles))
        self.assertTrue(any("Phase 4" in s or "Complete" in s for s in subtitles))

    async def test_autonomous_goal_executor_photo(self):
        executor = AutonomousGoalExecutor(self.agent)
        goal = "Please edit this photo to enhance lighting and add cyberpunk effects"
        report = await executor.execute(goal)

        self.assertIn("image enhancement is complete", report)
        self.assertIn("cyberpunk", report.lower())


if __name__ == "__main__":
    unittest.main()
