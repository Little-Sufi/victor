"""Device-free playback latency probe. Run with python -m tests.live_playback_benchmark."""

import asyncio
import json
import time

from core.gemini_live import VictorLiveAgent


async def sample():
    agent = VictorLiveAgent.__new__(VictorLiveAgent)
    agent.is_running = True
    agent.is_speaking = False
    agent._model_turn_active = True
    agent._discard_response_audio = False
    agent._audio_suppression_until = 0.0
    agent._last_playback_started = 0.0
    agent.audio_in_queue = asyncio.Queue()
    agent.audio_out_queue = asyncio.Queue()
    agent.on_status_change = None
    agent._apply_audio_dsp = lambda data: data
    writes = []
    agent._write_speaker = lambda data: writes.append(time.perf_counter())
    started = time.perf_counter()
    task = asyncio.create_task(agent._play_audio_loop())
    try:
        await agent.audio_out_queue.put(bytes(960))
        await asyncio.wait_for(agent.audio_out_queue.join(), 1.0)
        await asyncio.sleep(0.12)
        return {
            "first_write_ms": round((writes[0] - started) * 1000, 2),
            "network_gap_ms": 120,
            "model_turn_active": agent._model_turn_active,
            "speaker_echo_gate_still_closed": agent.is_speaking,
        }
    finally:
        agent.is_running = False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def main():
    samples = [await sample() for _ in range(3)]
    print(json.dumps({"workload": "synthetic PCM, no device or provider", "samples": samples}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
