"""Stands between the app and the test server, so a UI test can take the connection away.

flaky_proxy.py [listen] [server] [control]: GET /off and /on on the control port cut and restore it.
The ports must have the same number of digits, because addresses inside requests are replaced in place.
"""
import asyncio
import sys

LISTEN, SERVER, CONTROL = (int(value) for value in (sys.argv[1:] + ['8002', '8001', '8003'][len(sys.argv) - 1:]))
online = True
open_connections = set()


async def pump(reader, writer, change=lambda data: data):
    try:
        while data := await reader.read(65536):
            writer.write(change(data))
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()


async def connect(reader, writer):
    if not online:
        writer.close()
        return
    upstream_reader, upstream_writer = await asyncio.open_connection('127.0.0.1', SERVER)
    pair = {writer, upstream_writer}
    open_connections.update(pair)
    here, there = f'127.0.0.1:{LISTEN}'.encode(), f'127.0.0.1:{SERVER}'.encode()
    await asyncio.gather(pump(reader, upstream_writer, lambda data: data.replace(here, there)), pump(upstream_reader, writer))
    open_connections.difference_update(pair)


async def control(reader, writer):
    global online
    line = (await reader.readline()).split()
    online = b'/off' not in line
    if not online:
        for connection in list(open_connections):
            connection.close()
    writer.write(b'HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n')
    await writer.drain()
    writer.close()


async def main():
    servers = [await asyncio.start_server(connect, '127.0.0.1', LISTEN), await asyncio.start_server(control, '127.0.0.1', CONTROL)]
    await asyncio.gather(*(server.serve_forever() for server in servers))


asyncio.run(main())
