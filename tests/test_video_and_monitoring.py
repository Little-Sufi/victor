"""Tests for VICTOR Video Editing Pipeline, Continuous Monitoring, and Autonomous Execution."""

import os
import tempfile
import unittest
import numpy as np
import cv2

from core.gemini_live import VictorLiveAgent
from core.tool_registry import ToolRuntime


class VideoAndMonitoringTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = VictorLiveAgent(initialize_client=False)
        self.runtime = ToolRuntime(self.agent)

    def _create_clip(self, path: str, width: int = 320, height: int = 240, frames: int = 24, text: str = "Clip"):
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        out = cv2.VideoWriter(path, fourcc, 24.0, (width, height))
        for i in range(frames):
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            cv2.putText(frame, f"{text} {i}", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            out.write(frame)
        out.release()

    def test_video_pipeline_concat_and_render(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            clip1 = os.path.join(tmpdir, "clip1.mp4")
            clip2 = os.path.join(tmpdir, "clip2.mp4")
            output = os.path.join(tmpdir, "final_project.mp4")

            self._create_clip(clip1, text="Alpha")
            self._create_clip(clip2, text="Beta")

            res = self.agent.edit_video_pipeline(
                video_paths=f"{clip1}, {clip2}",
                output_path=output,
                action="concatenate"
            )

            self.assertIn("Video Editing Complete", res)
            self.assertTrue(os.path.exists(output))
            self.assertGreater(os.path.getsize(output), 1000)

            # Check rendered video properties
            cap = cv2.VideoCapture(output)
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()
            self.assertEqual(frame_count, 48)

    def test_video_pipeline_watermark_and_resolution(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            clip1 = os.path.join(tmpdir, "raw.mp4")
            output = os.path.join(tmpdir, "branded.mp4")

            self._create_clip(clip1, width=320, height=240, frames=15)

            res = self.agent.edit_video_pipeline(
                video_paths=clip1,
                output_path=output,
                target_resolution="640x480",
                watermark_text="VICTOR AUTOMATION"
            )

            self.assertIn("Video Editing Complete", res)
            self.assertTrue(os.path.exists(output))

            cap = cv2.VideoCapture(output)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()
            self.assertEqual((w, h), (640, 480))

    async def test_monitor_and_manage_background_task(self):
        # Start a quick background task that echoes output
        start_res = self.agent.start_background_task("echo 'Processing milestone 1' && sleep 0.2 && echo 'Processing milestone 2'", "TestJob")
        self.assertIn("started successfully", start_res)

        # Monitor until completion
        monitor_res = await self.agent.monitor_and_manage_task("TestJob", max_duration_seconds=5, check_interval=0.2)
        self.assertIn("finished", monitor_res)
        self.assertIn("exit code 0", monitor_res)

    async def test_execute_continuous_pipeline(self):
        pipeline_json = """
        [
            {"tool": "get_current_time", "args": {}},
            {"command": "echo 'Artifact generated successfully'"},
            {"tool": "get_system_status", "args": {}}
        ]
        """
        res = await self.agent.execute_continuous_pipeline(pipeline_json)
        self.assertIn("3 steps completed", res)
        self.assertIn("Artifact generated successfully", res)
        self.assertIn("get_current_time", res)


if __name__ == "__main__":
    unittest.main()
