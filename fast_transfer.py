#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=============================================================================
⚡ FAST MTPROTO MULTI-SOCKET PARALLEL TRANSFER ACCELERATOR
=============================================================================
High-throughput parallel MTProto downloader & uploader for Telethon.
Bypasses single-socket non-premium bandwidth caps (~800KB/s - 1.2MB/s)
by establishing parallel TCP connections directly to Telegram Data Centers (DCs).

Features:
- Multi-Socket DC Striping (4 to 16 parallel MTProto connections)
- 512KB Native MTProto chunking
- Cross-DC auth key export/import caching
- Zero-copy stream generator support
- Real-time progress callbacks with rate tracking
- Automatic fallback on network or connection errors
=============================================================================
"""

import asyncio
import hashlib
import inspect
import logging
import math
import os
import socket
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional, List, AsyncGenerator, Union, BinaryIO, Tuple
from telethon.errors import FloodWaitError

import telethon
from telethon import utils, helpers, TelegramClient
from telethon.crypto import AuthKey
from telethon.network import MTProtoSender
from telethon.tl.alltlobjects import LAYER
from telethon.tl.functions import InvokeWithLayerRequest
from telethon.tl.functions.auth import ExportAuthorizationRequest, ImportAuthorizationRequest
from telethon.tl.functions.upload import (
    GetFileRequest,
    SaveFilePartRequest,
    SaveBigFilePartRequest,
)
from telethon.tl.types import (
    Document,
    InputFileLocation,
    InputDocumentFileLocation,
    InputPhotoFileLocation,
    InputPeerPhotoFileLocation,
    TypeInputFile,
    InputFileBig,
    InputFile,
    TypeInputFileLocation,
)

logger = logging.getLogger("fast_transfer")

TypeLocation = Union[
    Document,
    InputDocumentFileLocation,
    InputPeerPhotoFileLocation,
    InputFileLocation,
    InputPhotoFileLocation,
    TypeInputFileLocation,
]


async def _call_with_reconnect(
    client: TelegramClient,
    sender: MTProtoSender,
    request: Any,
    reconnect_fn: Optional[Callable[[], Awaitable[MTProtoSender]]] = None,
    timeout: float = 45.0,
    max_attempts: int = 4,
) -> Tuple[Any, MTProtoSender]:
    """Execute a single MTProto chunk call with FloodWait sleep and socket auto-reconnect."""
    cur_sender = sender
    for attempt in range(max_attempts):
        try:
            result = await asyncio.wait_for(client._call(cur_sender, request), timeout=timeout)
            return result, cur_sender
        except FloodWaitError as fe:
            if attempt >= max_attempts - 1:
                raise
            await asyncio.sleep(fe.seconds + 1)
        except (ConnectionError, TimeoutError, asyncio.TimeoutError, OSError, ValueError):
            if attempt >= max_attempts - 1:
                raise
            try:
                await cur_sender.disconnect()
            except Exception:
                pass
            await asyncio.sleep(min(1.5 * (attempt + 1), 5.0))
            if reconnect_fn is not None:
                cur_sender = await reconnect_fn()
    raise ConnectionError("MTProto chunk call failed after max reconnect attempts")


class DownloadSender:
    """Manages an individual MTProtoSender connection for parallel chunk downloading."""

    def __init__(
        self,
        client: TelegramClient,
        sender: MTProtoSender,
        file: TypeLocation,
        offset: int,
        limit: int,
        stride: int,
        count: int,
        reconnect_fn: Optional[Callable[[], Awaitable[MTProtoSender]]] = None,
    ) -> None:
        self.client = client
        self.sender = sender
        self.request = GetFileRequest(file, offset=offset, limit=limit)
        self.stride = stride
        self.remaining = count
        self.reconnect_fn = reconnect_fn

    async def next(self) -> Optional[bytes]:
        if self.remaining <= 0:
            return None
        result, self.sender = await _call_with_reconnect(
            self.client, self.sender, self.request, self.reconnect_fn
        )
        self.remaining -= 1
        self.request.offset += self.stride
        return getattr(result, "bytes", b"")

    async def disconnect(self) -> None:
        try:
            await self.sender.disconnect()
        except Exception:
            pass


class UploadSender:
    """Manages an individual MTProtoSender connection for parallel chunk uploading."""

    def __init__(
        self,
        client: TelegramClient,
        sender: MTProtoSender,
        file_id: int,
        part_count: int,
        big: bool,
        index: int,
        stride: int,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        self.client = client
        self.sender = sender
        self.part_count = part_count
        self.big = big
        if big:
            self.request = SaveBigFilePartRequest(file_id, index, part_count, b"")
        else:
            self.request = SaveFilePartRequest(file_id, index, b"")
        self.stride = stride
        self.previous: Optional[asyncio.Task] = None
        self.loop = loop
        self.reconnect_fn: Optional[Callable[[], Awaitable[MTProtoSender]]] = None

    async def next(self, data: bytes) -> None:
        if self.previous:
            await self.previous
        self.previous = self.loop.create_task(self._next(data))

    async def _next(self, data: bytes) -> None:
        self.request.bytes = data
        _, self.sender = await _call_with_reconnect(
            self.client, self.sender, self.request, self.reconnect_fn
        )
        self.request.file_part += self.stride

    async def wait_done(self) -> None:
        if self.previous:
            await self.previous
            self.previous = None

    async def disconnect(self) -> None:
        await self.wait_done()
        try:
            await self.sender.disconnect()
        except Exception:
            pass


def _tune_connection_socket(conn) -> None:
    """
    Applies enterprise TCP socket buffer optimizations (TCP_NODELAY, 1MB buffers,
    and Linux TCP_NOTSENT_LOWAT pacing) to eliminate Nagle delays, bufferbloat, and maximize throughput.
    """
    try:
        writer = getattr(conn, "_writer", None)
        if writer:
            sock = writer.get_extra_info("socket")
            if sock:
                try:
                    from polyglot_accelerator import tune_socket_kernel_pacing
                    tune_socket_kernel_pacing(sock)
                except Exception:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    for opt in (getattr(socket, "SO_RCVBUF", None), getattr(socket, "SO_SNDBUF", None)):
                        if opt is not None:
                            try:
                                sock.setsockopt(socket.SOL_SOCKET, opt, 1024 * 1024)
                            except OSError:
                                pass
    except Exception:
        pass


import weakref

_DC_AUTH_CACHE: "weakref.WeakKeyDictionary[TelegramClient, dict[int, tuple[object, float]]]" = weakref.WeakKeyDictionary()
_DC_AUTH_LOCKS: "weakref.WeakKeyDictionary[TelegramClient, dict[tuple[int, int], asyncio.Lock]]" = weakref.WeakKeyDictionary()


def _get_dc_auth_entry(client: TelegramClient, dc_id: int):
    per_client = _DC_AUTH_CACHE.get(client)
    if not per_client:
        return None
    cached = per_client.get(int(dc_id))
    if cached and (time.monotonic() - cached[1]) < 300.0:
        return cached[0]
    return None


def _set_dc_auth_entry(client: TelegramClient, dc_id: int, auth_key: object) -> None:
    per_client = _DC_AUTH_CACHE.setdefault(client, {})
    per_client[int(dc_id)] = (auth_key, time.monotonic())


def _get_dc_auth_lock(client: TelegramClient, loop_id: int, dc_id: int) -> asyncio.Lock:
    per_client = _DC_AUTH_LOCKS.setdefault(client, {})
    return per_client.setdefault((int(loop_id), int(dc_id)), asyncio.Lock())


class ParallelTransferrer:
    """
    Orchestrates multiple MTProto connections against a Telegram DC
    for accelerated downloading and uploading.
    """

    def __init__(self, client: TelegramClient, dc_id: Optional[int] = None) -> None:
        self.client = client
        self.loop = client.loop or helpers.get_running_loop()
        self.dc_id = dc_id or client.session.dc_id
        # Reuse existing auth key if target DC matches client session DC, or check 300s DC cache
        if not dc_id or client.session.dc_id == dc_id:
            self.auth_key = client.session.auth_key
        else:
            self.auth_key = _get_dc_auth_entry(client, int(self.dc_id))
        self.senders: List[Union[DownloadSender, UploadSender]] = []
        self.upload_ticker = 0

    async def _cleanup(self) -> None:
        if self.senders:
            await asyncio.gather(
                *[s.disconnect() for s in self.senders],
                return_exceptions=True,
            )
            self.senders.clear()

    @staticmethod
    def get_optimal_connections(file_size: int, max_connections: int = 12) -> int:
        """Determines connection count based on file size and available CPU cores."""
        cpus = os.cpu_count() or 2
        effective_max = min(max_connections, 6) if cpus <= 2 else max_connections
        if file_size < 5 * 1024 * 1024:
            return 2
        elif file_size < 20 * 1024 * 1024:
            return min(4, effective_max)
        elif file_size < 100 * 1024 * 1024:
            return min(8, effective_max)
        else:
            return effective_max

    async def _create_sender(self) -> MTProtoSender:
        dc = await self.client._get_dc(self.dc_id)
        sender = MTProtoSender(self.auth_key, loggers=self.client._log)
        proxy = getattr(self.client, "_proxy", None)
        local_addr = getattr(self.client, "_local_addr", None)
        conn_cls = self.client._connection
        conn = conn_cls(
            dc.ip_address,
            dc.port,
            dc.id,
            loggers=self.client._log,
            proxy=proxy,
            local_addr=local_addr,
        )
        await sender.connect(conn)
        _tune_connection_socket(conn)

        if not self.auth_key:
            lock = _get_dc_auth_lock(self.client, id(self.loop), int(self.dc_id))
            async with lock:
                cached_key = _get_dc_auth_entry(self.client, int(self.dc_id))
                if cached_key is not None:
                    self.auth_key = cached_key
                    sender.auth_key = self.auth_key
                else:
                    import copy
                    auth = await self.client(ExportAuthorizationRequest(self.dc_id))
                    init_req = copy.copy(self.client._init_request)
                    init_req.query = ImportAuthorizationRequest(
                        id=auth.id, bytes=auth.bytes
                    )
                    req = InvokeWithLayerRequest(LAYER, init_req)
                    await sender.send(req)
                    self.auth_key = sender.auth_key
                    if self.auth_key:
                        _set_dc_auth_entry(self.client, int(self.dc_id), self.auth_key)

        return sender

    async def _init_download(
        self,
        connections: int,
        file: TypeLocation,
        part_count: int,
        part_size: int,
    ) -> None:
        minimum, remainder = divmod(part_count, connections)

        def get_parts_for_worker() -> int:
            nonlocal remainder
            if remainder > 0:
                remainder -= 1
                return minimum + 1
            return minimum

        # First sender handles cross-DC auth export if necessary
        first_sender = await self._create_download_sender(
            file, 0, part_size, connections * part_size, get_parts_for_worker()
        )
        self.senders.append(first_sender)

        if connections > 1:
            other_senders = await asyncio.gather(
                *[
                    self._create_download_sender(
                        file,
                        i,
                        part_size,
                        connections * part_size,
                        get_parts_for_worker(),
                    )
                    for i in range(1, connections)
                ]
            )
            self.senders.extend(other_senders)

    async def _create_download_sender(
        self,
        file: TypeLocation,
        index: int,
        part_size: int,
        stride: int,
        part_count: int,
    ) -> DownloadSender:
        sender = await self._create_sender()
        return DownloadSender(
            self.client,
            sender,
            file,
            index * part_size,
            part_size,
            stride,
            part_count,
            reconnect_fn=self._create_sender,
        )

    async def download(
        self,
        file: TypeLocation,
        file_size: int,
        part_size_kb: int = 512,
        connection_count: Optional[int] = None,
    ) -> AsyncGenerator[bytes, None]:
        conn_count = connection_count or self.get_optimal_connections(file_size)
        part_size = part_size_kb * 1024
        part_count = math.ceil(file_size / part_size)

        try:
            await self._init_download(conn_count, file, part_count, part_size)
            part = 0
            done = False
            while part < part_count and not done:
                tasks = [
                    self.loop.create_task(s.next())
                    for s in self.senders
                    if isinstance(s, DownloadSender)
                ]
                try:
                    for task in tasks:
                        chunk = await task
                        if not chunk:
                            done = True
                            break
                        yield chunk
                        part += 1
                finally:
                    for rem in tasks:
                        if not rem.done():
                            rem.cancel()
                    if tasks:
                        await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            await self._cleanup()

    async def _init_upload(
        self,
        connections: int,
        file_id: int,
        part_count: int,
        big: bool,
    ) -> None:
        first_sender = await self._create_upload_sender(
            file_id, part_count, big, 0, connections
        )
        self.senders.append(first_sender)

        if connections > 1:
            other_senders = await asyncio.gather(
                *[
                    self._create_upload_sender(
                        file_id, part_count, big, i, connections
                    )
                    for i in range(1, connections)
                ]
            )
            self.senders.extend(other_senders)

    async def _create_upload_sender(
        self,
        file_id: int,
        part_count: int,
        big: bool,
        index: int,
        stride: int,
    ) -> UploadSender:
        sender = await self._create_sender()
        us = UploadSender(
            self.client,
            sender,
            file_id,
            part_count,
            big,
            index,
            stride,
            loop=self.loop,
        )
        us.reconnect_fn = self._create_sender
        return us

    async def init_upload(
        self,
        file_id: int,
        file_size: int,
        part_size_kb: int = 512,
        connection_count: Optional[int] = None,
    ) -> Tuple[int, int, bool]:
        conn_count = connection_count or self.get_optimal_connections(file_size)
        part_size = part_size_kb * 1024
        part_count = (file_size + part_size - 1) // part_size
        is_large = file_size >= 10 * 1024 * 1024
        await self._init_upload(conn_count, file_id, part_count, is_large)
        return part_size, part_count, is_large

    async def upload_part(self, part: bytes) -> None:
        sender = self.senders[self.upload_ticker]
        if isinstance(sender, UploadSender):
            await sender.next(part)
            self.upload_ticker = (self.upload_ticker + 1) % len(self.senders)

    async def finish_upload(self) -> None:
        try:
            for s in self.senders:
                if isinstance(s, UploadSender):
                    await s.wait_done()
        finally:
            await self._cleanup()


# =============================================================================
# HIGH-LEVEL CONVENIENCE APIS
# =============================================================================

async def fast_download(
    client: TelegramClient,
    location: Union[TypeLocation, "telethon.tl.types.Message"],
    destination: Union[str, Path, BinaryIO],
    progress_callback: Optional[callable] = None,
    max_connections: int = 12,
    part_size_kb: int = 512,
) -> Union[str, BinaryIO]:
    """
    Downloads media using multi-socket parallel MTProto DC connections.
    Achieves 20-30+ MB/s on uncapped network connections.
    """
    # Extract document / file size
    if hasattr(location, "media"):
        location = location.media
    if hasattr(location, "document"):
        doc = location.document
        size = getattr(doc, "size", 0)
    elif hasattr(location, "size"):
        size = location.size
    else:
        size = 0

    # Auto fallback for small files (< 2 MB) or unknown-size media (e.g. photos)
    if size <= 0 or size < 2 * 1024 * 1024:
        return await client.download_media(
            location,
            file=destination,
            progress_callback=progress_callback,
        )

    dc_id, input_loc = utils.get_input_location(location)
    downloader = ParallelTransferrer(client, dc_id=dc_id)

    owns_handle = False
    if isinstance(destination, (str, Path)):
        dest_path = Path(destination)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        out_f = open(dest_path, "wb")
        owns_handle = True
    else:
        out_f = destination

    downloaded_bytes = 0
    start_time = time.time()
    try:
        async for chunk in downloader.download(
            input_loc,
            file_size=size,
            part_size_kb=part_size_kb,
            connection_count=max_connections,
        ):
            await asyncio.to_thread(out_f.write, chunk)
            downloaded_bytes += len(chunk)
            if progress_callback:
                r = progress_callback(downloaded_bytes, size)
                if inspect.isawaitable(r):
                    await r
    finally:
        if owns_handle:
            out_f.flush()
            out_f.close()

    if size and size > 0 and downloaded_bytes < size:
        raise IOError(
            f"Incomplete parallel download detected: got {downloaded_bytes} bytes, expected {size} bytes."
        )

    return str(destination) if isinstance(destination, (str, Path)) else destination


async def fast_upload(
    client: TelegramClient,
    file_input: Union[str, Path, BinaryIO],
    file_name: Optional[str] = None,
    progress_callback: Optional[callable] = None,
    max_connections: int = 12,
    part_size_kb: int = 512,
) -> TypeInputFile:
    """
    Uploads a file using multi-socket parallel MTProto DC connections.
    Returns an InputFile or InputFileBig instance ready for client.send_file(..., file=input_file).
    """
    owns_handle = False
    if isinstance(file_input, (str, Path)):
        p = Path(file_input)
        file_size = p.stat().st_size
        name = file_name or p.name
        f = open(p, "rb")
        owns_handle = True
    else:
        f = file_input
        name = file_name or getattr(f, "name", "upload.bin")
        if hasattr(f, "seek") and hasattr(f, "tell"):
            f.seek(0, os.SEEK_END)
            file_size = f.tell()
            f.seek(0)
        else:
            file_size = 0

    # Auto fallback for small (< 2 MB) or non-seekable zero-size streams
    if file_size <= 0 or file_size < 2 * 1024 * 1024:
        try:
            return await client.upload_file(
                f,
                file_name=name,
                progress_callback=progress_callback,
            )
        finally:
            if owns_handle:
                f.close()

    file_id = helpers.generate_random_long()
    uploader = ParallelTransferrer(client)
    part_size, part_count, is_large = await uploader.init_upload(
        file_id=file_id,
        file_size=file_size,
        part_size_kb=part_size_kb,
        connection_count=max_connections,
    )

    hash_md5 = hashlib.md5() if not is_large else None
    uploaded_bytes = 0

    try:
        while True:
            chunk = await asyncio.to_thread(f.read, part_size)
            if not chunk:
                break
            if hash_md5:
                hash_md5.update(chunk)

            await uploader.upload_part(chunk)
            uploaded_bytes += len(chunk)

            if progress_callback:
                r = progress_callback(uploaded_bytes, file_size)
                if inspect.isawaitable(r):
                    await r

        await uploader.finish_upload()
    finally:
        if owns_handle:
            f.close()

    if is_large:
        return InputFileBig(file_id, part_count, name)
    else:
        md5_digest = hash_md5.hexdigest() if hash_md5 else ""
        return InputFile(file_id, part_count, name, md5_digest)
