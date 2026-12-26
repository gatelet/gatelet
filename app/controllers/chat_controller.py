async def echo(ws, name: str):
    async for message in ws:
        await ws.send(f"{name} said: {message}")
