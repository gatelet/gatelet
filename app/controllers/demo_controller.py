import asyncio
import time


async def wait_async():
    await asyncio.sleep(1)  # waits without blocking other requests
    return {"type": "async"}


def wait_thread():
    time.sleep(1)  # blocking code runs in its own thread
    return {"type": "thread"}
