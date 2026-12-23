"""C5 forensic probe: does LOOP_COMPLETED/LOOP_REMEDIATING event feedback
re-enter handle_loop_completion in the real composed wiring?"""

from __future__ import annotations

import asyncio
import uuid


async def main() -> None:
    from autoforge_composition.composition_root import build_autoforge_system

    system = build_autoforge_system()
    await system.initialize()

    engine = system.kernel.orchestration_engine
    print("engine:", type(engine).__name__)
    print("kernel.event_bus:", type(system.kernel.event_bus).__name__)

    counts = {"complete": 0, "remediate": 0}
    orig = engine.handle_loop_completion

    async def wrapped(project_id, loop_result):
        status = loop_result.get("status")
        if status in counts:
            counts[status] += 1
        return await orig(project_id, loop_result)

    engine.handle_loop_completion = wrapped

    pid = uuid.uuid4()
    await engine.handle_loop_completion(pid, {"status": "complete", "loop_type": "coding"})
    await asyncio.sleep(1.0)
    print("after complete publish: handle_loop_completion invocations:", counts)

    counts["remediate"] = 0
    await engine.handle_loop_completion(pid, {"status": "remediate", "loop_type": "coding"})
    await asyncio.sleep(1.0)
    print("after remediate publish:", counts)


asyncio.run(main())
