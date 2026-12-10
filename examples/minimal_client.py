"""Smallest useful samvada client: print who we are, then send one message.

Needs only `aiohttp`. Usage:
    python minimal_client.py http://127.0.0.1:8000 <token> <destination-hash> "hello"
The core is the only thing it talks to, through the documented HTTP API (docs/api-v1.md).
"""
import asyncio
import sys

import aiohttp


async def main(url: str, token: str, dest: str, text: str) -> None:
    headers = {"Authorization": f"Bearer {token}"}          # every call carries the token
    async with aiohttp.ClientSession(headers=headers) as s:
        status = await (await s.get(f"{url}/api/v1/status")).json()
        print("I am", status["display_name"], status["address"])
        # sending needs an announce of the destination to have been heard (else 409 unknown_destination)
        r = await s.post(f"{url}/api/v1/conversations/{dest}/messages", json={"content": text})
        print(r.status, await r.json())


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:5]))
