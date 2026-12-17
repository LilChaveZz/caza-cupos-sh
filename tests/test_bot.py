import asyncio

from app.bot import _stop_monitor_task


def test_stop_monitor_task_cancels_running_task() -> None:
    async def run() -> None:
        async def wait_forever() -> None:
            await asyncio.Event().wait()

        task = asyncio.create_task(wait_forever())
        await asyncio.sleep(0)
        await _stop_monitor_task(task)
        assert task.cancelled()

    asyncio.run(run())
