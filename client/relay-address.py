"""Map the host's loopback SOCKS5 UDP relay address into this network namespace."""

import asyncio
import ipaddress
import socket
import os

host = "10.220.74.1"
port = int(os.environ.get("NEKOIMS_SOCKS_PORT", "2080"))


async def read_address(reader, family):
    if family == 1:
        return socket.inet_ntop(socket.AF_INET, await reader.readexactly(4))
    if family == 4:
        return socket.inet_ntop(socket.AF_INET6, await reader.readexactly(16))
    if family == 3:
        return (await reader.readexactly((await reader.readexactly(1))[0])).decode(
            "ascii"
        )
    raise ValueError("Unsupported SOCKS address")


async def client(reader, writer):
    upstream = None
    try:
        version, n = await reader.readexactly(2)
        methods = await reader.readexactly(n)
        if version != 5 or 0 not in methods:
            return
        writer.write(b"\x05\x00")
        await writer.drain()
        version, cmd, _, family = await reader.readexactly(4)
        await read_address(reader, family)
        await reader.readexactly(2)
        if version != 5 or cmd != 3:
            return
        response, upstream = await asyncio.wait_for(
            asyncio.open_connection(host, port), 3
        )
        upstream.write(b"\x05\x01\x00")
        await upstream.drain()
        if await response.readexactly(2) != b"\x05\x00":
            return
        upstream.write(bytes.fromhex("05030001000000000000"))
        await upstream.drain()
        v, code, _, atyp = await response.readexactly(4)
        bound = await read_address(response, atyp)
        port_bytes = await response.readexactly(2)
        if (
            v != 5
            or code
            or not (
                ipaddress.ip_address(bound).is_loopback
                or ipaddress.ip_address(bound).is_unspecified
            )
        ):
            return
        writer.write(b"\x05\x00\x00\x01" + socket.inet_aton(host) + port_bytes)
        await writer.drain()
        tasks = [
            asyncio.create_task(reader.read(1)),
            asyncio.create_task(response.read(1)),
        ]
        _, remaining = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in remaining:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.TimeoutError):
        pass
    finally:
        if upstream:
            upstream.close()
        writer.close()


async def main():
    server = await asyncio.start_server(client, "127.0.0.1", 12080)
    async with server:
        await server.serve_forever()


asyncio.run(main())
