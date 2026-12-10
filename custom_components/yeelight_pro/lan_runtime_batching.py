"""Same-tick batching and frame-ACK helpers for Yeelight Pro LAN control."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, Protocol

from homeassistant.exceptions import HomeAssistantError

from .lan_contract import build_set_properties_message, encode_lan_frame
from .lan_runtime_endpoints import LAN_ENDPOINT_GATEWAY, set_properties_message

_LOGGER = logging.getLogger(__name__)


class _LanRuntimeTransport(Protocol):
    """Narrow runtime state required for LAN frame write/ACK and batching."""

    endpoint_kind: str
    _builder: Any
    _writer: Any | None
    _reader_task: asyncio.Task[None] | None
    _health: Any
    _pending_acks: dict[int, asyncio.Future[dict[str, Any]]]


@dataclass(slots=True)
class _PendingPropertyBatch:
    """One in-flight same-tick batch of distinct gateway_set.prop nodes."""

    nodes: list[Mapping[str, Any]]
    seen_keys: set[tuple[Any, Any]]
    future: asyncio.Future[dict[str, Any] | None]
    flush_handle: asyncio.Handle | None = None


def _consume_future_exception(future: asyncio.Future[Any]) -> None:
    """Retrieve exceptions from abandoned futures to prevent loop warnings."""
    if not future.cancelled():
        future.exception()


# 网关团队确认：gateway_set.prop 单帧 JSON（含 CRLF 分隔符）不能超过 64KB，
# 超限会被网关拒收。合批只负责自己产出的帧不超限；单次调用自身超限时保持
# 与不合批时完全一致的直发行为。
_MAX_LAN_FRAME_BYTES = 64 * 1024


def _encoded_frame_size(nodes: list[Mapping[str, Any]]) -> int:
    """Return the encoded wire size of one gateway_set.prop frame.

    用固定占位 id 估长（与真实帧最多差 19 字节），不经过 builder，
    避免消费共享的消息 id 计数器。消息 id 必须为正，占位取 1。
    """
    return len(encode_lan_frame(build_set_properties_message(1, nodes=nodes)))


def begin_lan_send_and_wait(
    runtime: _LanRuntimeTransport,
    message: Mapping[str, Any],
) -> tuple[int | None, asyncio.Future[dict[str, Any]] | None]:
    """Synchronously buffer one LAN frame and register its ACK future."""
    writer = runtime._writer
    if writer is None:
        raise HomeAssistantError("Yeelight Pro LAN gateway is not connected")
    msg_id = message.get("id")
    ack_future: asyncio.Future[dict[str, Any]] | None = None
    if isinstance(msg_id, int):
        ack_future = asyncio.get_running_loop().create_future()
        ack_future.add_done_callback(_consume_future_exception)
        runtime._pending_acks[msg_id] = ack_future
    try:
        writer.write(encode_lan_frame(message))
    except BaseException:
        if isinstance(msg_id, int):
            runtime._pending_acks.pop(msg_id, None)
        raise
    return (msg_id if isinstance(msg_id, int) else None), ack_future


async def finish_lan_send_and_wait(
    runtime: _LanRuntimeTransport,
    message: Mapping[str, Any],
    message_id: int | None,
    ack_future: asyncio.Future[dict[str, Any]] | None,
    timeout: float,
) -> dict[str, Any] | None:
    """Drain the buffered frame and wait for the gateway ACK response."""
    writer = runtime._writer
    try:
        if writer is not None:
            await writer.drain()
        runtime._health.sent_count += 1
        if ack_future is None:
            return None
        try:
            return await asyncio.wait_for(ack_future, timeout=timeout)
        except TimeoutError:
            runtime._health.ack_timeout_count += 1
            _LOGGER.warning(
                "LAN ACK timeout for message %s (%s)",
                message_id,
                message.get("method", "?"),
            )
            if runtime._reader_task:
                runtime._reader_task.cancel()
            return None
    finally:
        if message_id is not None:
            runtime._pending_acks.pop(message_id, None)


@dataclass(slots=True)
class LanPropertyBatcher:
    """Coalesce same-tick gateway_set.prop calls for distinct nodes into one frame."""

    _pending: _PendingPropertyBatch | None = None
    _tasks: set[asyncio.Task[None]] = field(default_factory=set)

    async def async_set_properties(
        self,
        runtime: _LanRuntimeTransport,
        nodes: list[Mapping[str, Any]],
        *,
        scenes: list[Mapping[str, Any]] | None = None,
        timeout: float,
    ) -> dict[str, Any] | None:
        """Enqueue distinct gateway nodes in the current event-loop tick or send now."""
        if runtime.endpoint_kind != LAN_ENDPOINT_GATEWAY or scenes or not nodes:
            self.flush_now(runtime, timeout=timeout)
            message = set_properties_message(
                runtime._builder, runtime.endpoint_kind, nodes, scenes=scenes
            )
            if message.get("result") == "error":
                return message
            msg_id, ack_future = begin_lan_send_and_wait(runtime, message)
            return await finish_lan_send_and_wait(
                runtime, message, msg_id, ack_future, timeout=timeout
            )

        if runtime._writer is None:
            raise HomeAssistantError("Yeelight Pro LAN gateway is not connected")

        incoming_nodes: list[Mapping[str, Any]] = [dict(node) for node in nodes]
        if _encoded_frame_size(incoming_nodes) > _MAX_LAN_FRAME_BYTES:
            # 单次调用自身的帧已超 64KB：不合批，冲刷既有批次后按直发路径处理
            self.flush_now(runtime, timeout=timeout)
            message = set_properties_message(
                runtime._builder, runtime.endpoint_kind, incoming_nodes
            )
            if message.get("result") == "error":
                return message
            msg_id, ack_future = begin_lan_send_and_wait(runtime, message)
            return await finish_lan_send_and_wait(
                runtime, message, msg_id, ack_future, timeout=timeout
            )

        incoming_keys = [(node.get("nt"), node.get("id")) for node in incoming_nodes]
        batch = self._pending
        if batch is not None and any(key in batch.seen_keys for key in incoming_keys):
            self._dispatch(runtime, batch, timeout)
            batch = None

        if (
            batch is not None
            and _encoded_frame_size([*batch.nodes, *incoming_nodes])
            > _MAX_LAN_FRAME_BYTES
        ):
            # 并入后将超出 64KB：先按序冲刷既有批次，本轮调用改开新批
            self._dispatch(runtime, batch, timeout)
            batch = None

        if batch is None:
            loop = asyncio.get_running_loop()
            future: asyncio.Future[dict[str, Any] | None] = loop.create_future()
            future.add_done_callback(_consume_future_exception)
            batch = _PendingPropertyBatch(
                nodes=incoming_nodes,
                seen_keys=set(incoming_keys),
                future=future,
            )
            self._pending = batch
            batch.flush_handle = loop.call_soon(self._dispatch, runtime, batch, timeout)
        else:
            batch.nodes.extend(incoming_nodes)
            batch.seen_keys.update(incoming_keys)

        return await asyncio.shield(batch.future)

    def flush_now(self, runtime: _LanRuntimeTransport, *, timeout: float) -> None:
        """Synchronously buffer any queued batch before another outbound frame."""
        batch = self._pending
        if batch is not None:
            self._dispatch(runtime, batch, timeout)

    def flush_disconnected(self, reason: str) -> None:
        """Fail any queued same-tick batch when the LAN connection drops."""
        batch = self._pending
        if batch is None:
            return
        self._pending = None
        if batch.flush_handle is not None:
            batch.flush_handle.cancel()
            batch.flush_handle = None
        if not batch.future.done():
            batch.future.set_exception(
                HomeAssistantError("Yeelight Pro LAN gateway is not connected")
            )
            _LOGGER.debug("Flushed pending property batch: %s", reason)

    async def async_stop(self) -> None:
        """Cancel and await any in-flight batch drain/ACK tasks."""
        self.flush_disconnected("LAN runtime stopped")
        tasks = list(self._tasks)
        self._tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task

    def _dispatch(
        self,
        runtime: _LanRuntimeTransport,
        batch: _PendingPropertyBatch,
        timeout: float,
    ) -> None:
        """Synchronously buffer one coalesced frame and await its ACK in a task."""
        if self._pending is batch:
            self._pending = None
        if batch.flush_handle is not None:
            batch.flush_handle.cancel()
            batch.flush_handle = None
        if batch.future.done():
            return

        message = set_properties_message(
            runtime._builder, runtime.endpoint_kind, batch.nodes
        )
        if message.get("result") == "error":
            batch.future.set_result(message)
            return

        try:
            msg_id, ack_future = begin_lan_send_and_wait(runtime, message)
        except BaseException as err:
            batch.future.set_exception(err)
            return

        async def _await_ack() -> None:
            try:
                ack = await finish_lan_send_and_wait(
                    runtime, message, msg_id, ack_future, timeout=timeout
                )
            except asyncio.CancelledError:
                raise
            except BaseException as err:
                if not batch.future.done():
                    batch.future.set_exception(err)
                return
            if not batch.future.done():
                batch.future.set_result(ack)

        def _on_task_done(done_task: asyncio.Task[None]) -> None:
            self._tasks.discard(done_task)
            if not batch.future.done():
                batch.future.set_exception(
                    HomeAssistantError("Yeelight Pro LAN gateway is not connected")
                )

        task = asyncio.create_task(_await_ack())
        self._tasks.add(task)
        task.add_done_callback(_on_task_done)


__all__ = [
    "LanPropertyBatcher",
    "begin_lan_send_and_wait",
    "finish_lan_send_and_wait",
]
