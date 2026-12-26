"""Regression tests for the structured request-error contract."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientSession

from bosch_thermostat_client.connectors.http import HttpConnector
from bosch_thermostat_client.connectors.ivt import IVTXMPPConnector
from bosch_thermostat_client.connectors.xmpp import _PendingRequest
from bosch_thermostat_client.exceptions import (
    DeviceConnectionError,
    DeviceResponseError,
    DeviceServerError,
    EndpointNotFoundError,
    FailedAuthException,
)
from bosch_thermostat_client.gateway.base import BaseGateway
from bosch_thermostat_client.sensors.sensor import Sensor

from .gateway_test_server import GatewayTestServer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "exception"),
    (
        (401, FailedAuthException),
        (403, FailedAuthException),
        (404, EndpointNotFoundError),
        (500, DeviceServerError),
        (418, DeviceResponseError),
    ),
)
async def test_http_statuses_have_specific_exceptions(status, exception):
    """Consumers can distinguish credentials, absent endpoints, and 5xx."""
    async with GatewayTestServer() as server:
        async with ClientSession() as session:
            connector = HttpConnector(
                f"{server.host}:{server.port}", MagicMock(), loop=session
            )
            task = asyncio.create_task(connector.get("/test"))
            request = await server.receive_request()
            server.send_response(request, status=status)

            with pytest.raises(exception) as caught:
                await task

    if isinstance(caught.value, (EndpointNotFoundError, DeviceResponseError)):
        assert caught.value.path == "/test"
        assert caught.value.status == status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "exception"),
    (
        (401, FailedAuthException),
        (403, FailedAuthException),
        (404, EndpointNotFoundError),
        (500, DeviceServerError),
        (418, DeviceResponseError),
    ),
)
async def test_http_put_failure_reaches_raw_put(status, exception):
    """Rejected writes must reach the integration, without a second request."""
    async with GatewayTestServer() as server:
        async with ClientSession() as session:
            encryption = MagicMock()
            encryption.encrypt.return_value = b"encrypted request"
            gateway = BaseGateway("gateway.invalid")
            gateway._connector = HttpConnector(
                f"{server.host}:{server.port}", encryption, loop=session
            )
            task = asyncio.create_task(gateway.raw_put("/test", "value"))
            request = await server.receive_request()
            assert request.method == "PUT"
            server.send_response(request, status=status, text="rejected")

            with pytest.raises(exception) as caught:
                await task
            assert server.awaiting_request_count == 0

    if isinstance(caught.value, (EndpointNotFoundError, DeviceResponseError)):
        assert caught.value.method == "PUT"
        assert caught.value.path == "/test"
        assert caught.value.status == status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body", "expected"), ((204, "", True), (200, "ok", "ok"))
)
async def test_http_put_success_preserves_return_value(status, body, expected):
    """A 204 or a successful response body remains compatible with callers."""
    async with GatewayTestServer() as server:
        async with ClientSession() as session:
            encryption = MagicMock()
            encryption.encrypt.return_value = b"encrypted request"
            connector = HttpConnector(
                f"{server.host}:{server.port}", encryption, loop=session
            )
            task = asyncio.create_task(connector.put("/test", "value"))
            request = await server.receive_request()
            server.send_response(request, status=status, text=body)
            assert await task == expected


@pytest.mark.asyncio
async def test_bad_json_is_a_response_error():
    """A 200 response with an unusable body must not leak a decoder error."""
    async with GatewayTestServer() as server:
        async with ClientSession() as session:
            encryption = MagicMock()
            encryption.json_decrypt.side_effect = ValueError("bad ciphertext")
            connector = HttpConnector(
                f"{server.host}:{server.port}", encryption, loop=session
            )
            task = asyncio.create_task(connector.get("/test"))
            request = await server.receive_request()
            server.send_response(
                request, text='{"not":"decryptable"}', content_type="application/json"
            )

            with pytest.raises(DeviceResponseError) as caught:
                await task

    assert caught.value.path == "/test"


@pytest.mark.asyncio
async def test_raw_put_does_not_hide_connector_failures():
    """The integration must receive a failed raw write instead of ``None``."""
    gateway = BaseGateway("gateway.invalid")
    failure = DeviceConnectionError("offline", path="/test")
    gateway._connector = SimpleNamespace(
        get=AsyncMock(side_effect=failure),
        put=AsyncMock(side_effect=failure),
    )

    assert await gateway.raw_query("test") is None
    with pytest.raises(DeviceConnectionError):
        await gateway.raw_put("test", "value")


@pytest.mark.asyncio
async def test_invalid_raw_put_path_is_a_programming_error():
    gateway = BaseGateway("gateway.invalid")
    assert await gateway.raw_query("") is None
    with pytest.raises(ValueError):
        await gateway.raw_put(None, "value")


def test_sensor_uses_the_error_type_not_a_message_fragment():
    sensor = Sensor(
        attr_id="sensor1", path="/sensor1", connector=AsyncMock(), name="sensor1"
    )
    assert sensor._is_missing_endpoint_error(EndpointNotFoundError("missing"))
    assert not sensor._is_missing_endpoint_error(
        DeviceResponseError("HTTP/1.1 404 embedded in arbitrary text")
    )


@pytest.mark.asyncio
async def test_xmpp_5xx_is_a_structured_server_error():
    connector = IVTXMPPConnector.__new__(IVTXMPPConnector)
    future = asyncio.get_running_loop().create_future()
    connector._pending = {
        1: _PendingRequest(future=future, method="get", path="/gateway/uuid")
    }
    connector.main_listener(
        {"type": "chat", "body": "HTTP/1.0 503 Unavailable\r\rSeq-No: 1\r\r"}
    )

    with pytest.raises(DeviceServerError) as caught:
        await future
    assert caught.value.status == 503
    assert caught.value.retryable is True
