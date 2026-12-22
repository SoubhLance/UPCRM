import asyncio
import random

# Configurable probabilities
FAILURE_PROBABILITY = 0.05     # 5% chance of outright failure
OPEN_PROBABILITY = 0.70        # 70% chance of opening (if delivered)
CLICK_PROBABILITY = 0.30       # 30% chance of clicking (if opened)
STEP_SECONDS = 0.1

async def send_message(recipient: str, message: str, on_status) -> bool:
    """
    Simulates one message: sent -> delivered -> opened -> clicked, or failed.
    Nothing leaves the server. `recipient` and `message` are what a real provider
    would need; never log them.

    Calls on_status(status) for every step. Returns False if delivery failed.
    """
    on_status("sent")
    await asyncio.sleep(STEP_SECONDS)

    if random.random() < FAILURE_PROBABILITY:
        on_status("failed")
        return False

    on_status("delivered")
    await asyncio.sleep(STEP_SECONDS)

    if random.random() < OPEN_PROBABILITY:
        on_status("opened")
        await asyncio.sleep(STEP_SECONDS)

        if random.random() < CLICK_PROBABILITY:
            on_status("clicked")
    return True
