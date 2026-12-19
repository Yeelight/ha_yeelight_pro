"""Liveness-probe edge cases of the LAN gateway runtime."""

from __future__ import annotations

import asyncio
import socket

import pytest

from custom_components.yeelight_pro.lan_contract import (
    decode_lan_frames,
    encode_lan_frame,
)

from .test_lan_runtime_recovery import connected_runtime


@pytest.mark.asyncio
async def test_probe_that_cannot_be_sent_is_treated_as_a_dead_connection(monkeypatch):
    """A gateway that stopped reading blocks the probe write: do not wait on it."""
    from custom_components.yeelight_pro import lan_runtime as lan_runtime_module

    monkeypatch.setattr(lan_runtime_module, "_LAN_IDLE_PROBE_AFTER", 0.05)
    monkeypatch.setattr(lan_runtime_module, "_LAN_PROBE_REPLY_TIMEOUT", 0.05)
    monkeypatch.setattr(lan_runtime_module, "_LAN_RECONNECT_DELAY_MIN", 0.01)
    connections = 0
    release_first_socket = asyncio.Event()

    async def peer(reader, writer):
        nonlocal connections
        connections += 1
        try:
            if connections == 1:
                # Accept the first socket but never read from it until the test is done.
                await release_first_socket.wait()
                return
            while request := await reader.readline():
                message = decode_lan_frames(request)[0]
                writer.write(encode_lan_frame({"id": message["id"], "rooms": []}))
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def receive(message):
        return None

    def shrink_send_buffer(sock):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192)

    async with connected_runtime(
        peer, receive, prepare_client=shrink_send_buffer
    ) as runtime:
        # The peer never reads: push the writer above its high-water mark so drain() stalls.
        for _ in range(8):
            runtime._writer.write(b"x" * 65536)
        async with asyncio.timeout(3):
            while not (connections == 2 and runtime.health.connected):
                await asyncio.sleep(0.01)
        assert runtime.health.reconnect_attempts >= 1
        release_first_socket.set()
