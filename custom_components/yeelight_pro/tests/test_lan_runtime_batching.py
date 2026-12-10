"""Tests for same-tick LAN gateway_set.prop multi-node batching."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import pytest

from homeassistant.exceptions import HomeAssistantError

from custom_components.yeelight_pro.lan_contract import (
    decode_lan_frames,
    encode_lan_frame,
)
from custom_components.yeelight_pro.lan_runtime import (
    LAN_ENDPOINT_WIFI_PANEL,
    LanGatewayRuntime,
)


class _AutoAckLanTransport:
    """In-memory TCP reader/writer double that ACKs gateway/device set frames."""

    def __init__(self, *, drain_error: BaseException | None = None) -> None:
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._drain_error = drain_error
        self.written: list[bytes] = []
        self.closed = False

    async def read(self, size: int) -> bytes:
        return await self._queue.get()

    def write(self, data: bytes) -> None:
        self.written.append(data)
        for frame in decode_lan_frames(data):
            if (
                frame.get("method")
                in ("gateway_set.prop", "device_set.prop", "gateway_set.event")
                and isinstance(frame.get("id"), int)
            ):
                ack = (
                    f'{{"id":{frame["id"]},"result":"ok","data":{{}}}}\r\n'
                ).encode()
                self._queue.put_nowait(ack)

    async def drain(self) -> None:
        if self._drain_error is not None:
            raise self._drain_error

    def close(self) -> None:
        self.closed = True
        self._queue.put_nowait(b"")

    async def wait_closed(self) -> None:
        return None


@pytest.mark.asyncio
async def test_lan_runtime_coalesces_same_tick_distinct_nodes_into_one_frame() -> None:
    """Concurrent writes to distinct nodes on one gateway should share one frame."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    try:
        ack1, ack2, ack3 = await asyncio.gather(
            runtime.async_set_properties(
                [{"id": 1001, "nt": 2, "set": {"l": 100, "ct": 3000}}]
            ),
            runtime.async_set_properties(
                [{"id": 2001, "nt": 4, "set": {"l": 100, "ct": 3000}}]
            ),
            runtime.async_set_properties(
                [{"id": 2002, "nt": 4, "set": {"l": 80, "ct": 4000}}]
            ),
        )
        assert ack1 is not None and ack1["result"] == "ok"
        assert ack2 == ack1 and ack3 == ack1

        frames = [decode_lan_frames(frame)[0] for frame in transport.written]
        assert len(frames) == 1
        assert frames[0]["method"] == "gateway_set.prop"
        assert [node["id"] for node in frames[0]["nodes"]] == [1001, 2001, 2002]
        assert runtime.health.sent_count == 1
        assert runtime.health.ack_count == 1
    finally:
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_lan_runtime_splits_same_node_writes_in_same_tick() -> None:
    """Repeated writes to the same (nt, id) in one tick must flush in FIFO order."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    try:
        ack1, ack2 = await asyncio.gather(
            runtime.async_set_properties([{"id": 2001, "nt": 4, "set": {"l": 20}}]),
            runtime.async_set_properties([{"id": 2001, "nt": 4, "set": {"l": 100}}]),
        )
        assert ack1 is not None and ack1["result"] == "ok"
        assert ack2 is not None and ack2["result"] == "ok"

        frames = [decode_lan_frames(frame)[0] for frame in transport.written]
        assert len(frames) == 2
        assert frames[0]["nodes"] == [{"id": 2001, "nt": 4, "set": {"l": 20}}]
        assert frames[1]["nodes"] == [{"id": 2001, "nt": 4, "set": {"l": 100}}]
    finally:
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_lan_runtime_preserves_wire_order_across_scene_and_event() -> None:
    """Bypass frames (scenes, gateway_set.event) must flush queued writes first."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    try:
        event_msg = runtime._builder.set_event(
            nodes=[{"id": 3001, "nt": 2, "value": "panel.click", "params": {"key": 1}}]
        )
        ack1, ack_scene, ack2, ack_event = await asyncio.gather(
            runtime.async_set_properties([{"id": 1001, "nt": 2, "set": {"p": False}}]),
            runtime.async_set_properties([], scenes=[{"id": 413, "duration": 500}]),
            runtime.async_set_properties([{"id": 1002, "nt": 2, "set": {"p": True}}]),
            runtime.async_send_and_wait(event_msg),
        )
        assert all(ack is not None and ack["result"] == "ok" for ack in (ack1, ack_scene, ack2, ack_event))

        frames = [decode_lan_frames(frame)[0] for frame in transport.written]
        assert len(frames) == 4
        assert frames[0]["nodes"] == [{"id": 1001, "nt": 2, "set": {"p": False}}]
        assert frames[1]["scenes"] == [{"id": 413, "duration": 500}]
        assert frames[2]["nodes"] == [{"id": 1002, "nt": 2, "set": {"p": True}}]
        assert frames[3]["method"] == "gateway_set.event"
    finally:
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_lan_runtime_caller_cancel_does_not_abort_shared_batch() -> None:
    """Cancelling one caller must not cancel the shared batch for remaining callers."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    try:
        task1 = asyncio.create_task(
            runtime.async_set_properties([{"id": 1001, "nt": 2, "set": {"l": 80}}])
        )
        task2 = asyncio.create_task(
            runtime.async_set_properties([{"id": 2001, "nt": 4, "set": {"l": 80}}])
        )
        await asyncio.sleep(0)
        task1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task1
        ack2 = await task2
        assert ack2 is not None and ack2["result"] == "ok"
    finally:
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_lan_runtime_stop_fails_dispatched_unstarted_batch_task() -> None:
    """Stopping right after dispatch (before _await_ack runs) must unblock callers."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    caller = asyncio.create_task(
        runtime.async_set_properties([{"id": 1001, "nt": 2, "set": {"p": True}}])
    )
    # Yield once so caller queues batch; flush_now creates the ACK task without starting it.
    await asyncio.sleep(0)
    runtime._prop_batcher.flush_now(runtime, timeout=5.0)
    (ack_task,) = tuple(runtime._prop_batcher._tasks)
    ack_task.cancel()
    try:
        with pytest.raises(HomeAssistantError, match="not connected"):
            await asyncio.wait_for(caller, timeout=1.0)
    finally:
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_lan_runtime_drain_error_propagates_without_incrementing_sent_count() -> None:
    """Drain errors on fire-and-forget frames must propagate and not count as sent."""
    transport = _AutoAckLanTransport(drain_error=TimeoutError("drain stalled"))

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    try:
        with pytest.raises(TimeoutError, match="drain stalled"):
            await runtime.async_send_and_wait({"method": "gateway_set.prop", "nodes": []})
        assert runtime.health.sent_count == 0
        assert runtime.health.ack_timeout_count == 0
    finally:
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_lan_runtime_bypasses_batching_for_wifi_panel() -> None:
    """WiFi panel endpoints must send immediately as device_set.prop without batching."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(
        host="192.168.1.21",
        endpoint_kind=LAN_ENDPOINT_WIFI_PANEL,
        open_connection=_open,
    )
    await runtime.async_start(AsyncMock())
    try:
        ack1, ack2 = await asyncio.gather(
            runtime.async_set_properties([{"id": 1, "nt": 2, "set": {"1-p": True}}]),
            runtime.async_set_properties([{"id": 2, "nt": 2, "set": {"1-p": True}}]),
        )
        assert ack1 is not None and ack1["result"] == "ok"
        assert ack2 is not None and ack2["result"] == "ok"
        frames = [decode_lan_frames(frame)[0] for frame in transport.written]
        assert len(frames) == 2
        assert all(frame["method"] == "device_set.prop" for frame in frames)
    finally:
        await runtime.async_stop()


def _fat_node(node_id: int, payload_size: int) -> dict[str, Any]:
    """One gateway node whose encoded frame is roughly `payload_size` bytes."""
    return {"id": node_id, "nt": 2, "set": {"l": 10, "note": "x" * payload_size}}


@pytest.mark.asyncio
async def test_lan_runtime_splits_batch_before_frame_exceeds_64k_cap() -> None:
    """Merging nodes that would push one frame past the 64KB cap flushes first."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    try:
        ack1, ack2 = await asyncio.gather(
            runtime.async_set_properties([_fat_node(3001, 40000)]),
            runtime.async_set_properties([_fat_node(3002, 40000)]),
        )
        assert ack1 is not None and ack1["result"] == "ok"
        assert ack2 is not None and ack2["result"] == "ok"

        frames = [decode_lan_frames(frame)[0] for frame in transport.written]
        assert len(frames) == 2
        assert [node["id"] for node in frames[0]["nodes"]] == [3001]
        assert [node["id"] for node in frames[1]["nodes"]] == [3002]
        assert all(len(encode_lan_frame(frame)) <= 64 * 1024 for frame in frames)
        assert runtime.health.ack_count == 2
    finally:
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_lan_runtime_coalesces_nodes_below_frame_size_cap() -> None:
    """Nodes whose merged frame stays within the cap keep sharing one frame."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    try:
        ack1, ack2 = await asyncio.gather(
            runtime.async_set_properties([_fat_node(5001, 30000)]),
            runtime.async_set_properties([_fat_node(5002, 30000)]),
        )
        assert ack1 is not None and ack1["result"] == "ok"
        assert ack2 is not None and ack2["result"] == "ok"

        frames = [decode_lan_frames(frame)[0] for frame in transport.written]
        assert len(frames) == 1
        assert [node["id"] for node in frames[0]["nodes"]] == [5001, 5002]
        assert len(encode_lan_frame(frames[0])) <= 64 * 1024
        assert runtime.health.ack_count == 1
    finally:
        await runtime.async_stop()


@pytest.mark.asyncio
async def test_lan_runtime_sends_oversized_single_call_without_batching() -> None:
    """A single call whose own frame exceeds the cap is sent directly, after flushing."""
    transport = _AutoAckLanTransport()

    async def _open(host: str, port: int) -> tuple[_AutoAckLanTransport, _AutoAckLanTransport]:
        return transport, transport

    runtime = LanGatewayRuntime(host="192.168.1.20", open_connection=_open)
    await runtime.async_start(AsyncMock())
    try:
        queued, direct = await asyncio.gather(
            runtime.async_set_properties([{"id": 4001, "nt": 2, "set": {"l": 50}}]),
            runtime.async_set_properties(
                [_fat_node(4002, 40000), _fat_node(4003, 40000)]
            ),
        )
        assert queued is not None and queued["result"] == "ok"
        assert direct is not None and direct["result"] == "ok"

        frames = [decode_lan_frames(frame)[0] for frame in transport.written]
        assert len(frames) == 2
        assert [node["id"] for node in frames[0]["nodes"]] == [4001]
        assert [node["id"] for node in frames[1]["nodes"]] == [4002, 4003]
        assert all(frame["method"] == "gateway_set.prop" for frame in frames)
    finally:
        await runtime.async_stop()
