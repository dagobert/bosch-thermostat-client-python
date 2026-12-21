"""Bosch Themrostat errors."""

from bosch_thermostat_client.const import APP_JSON


class BoschException(Exception):
    """Base error for bosch_Thermostat."""


class DeviceException(BoschException):
    """
    Invalid request.

    Unable to fulfill request.
    Raised when host or API cannot be reached.
    """

    pass


class DeviceRequestError(DeviceException):
    """A failed request with machine-readable context for consumers.

    ``DeviceException`` remains the public compatibility base class.  The
    additional attributes let integrations decide whether an error is a
    missing capability, a temporary gateway failure, or a request that may be
    retried without parsing the human-readable error message.
    """

    retryable = False

    def __init__(self, message, *, method=None, path=None, status=None):
        super().__init__(message)
        self.method = method
        self.path = path
        self.status = status


class DeviceConnectionError(DeviceRequestError):
    """A request failed before a complete response was received."""

    retryable = True


class EndpointNotFoundError(DeviceRequestError):
    """The gateway answered that an endpoint is not available."""


class DeviceResponseError(DeviceRequestError):
    """The gateway returned a malformed or otherwise unusable response."""


class DeviceServerError(DeviceResponseError):
    """The gateway returned a temporary 5xx server error."""

    retryable = True


class MsgException(DeviceRequestError):
    """
    Invalid request.

    Unable to fulfill request.
    Raised when host or API cannot be reached.
    """

    pass


class MsgConnectionError(MsgException, DeviceConnectionError):
    """A message failed because the connection timed out or dropped.

    Both parents on purpose: callers retrying on MsgException keep working,
    and a consumer asking "was the device unreachable?" via
    DeviceConnectionError gets the same answer it gets from the HTTP
    connector. A gateway that answers 4xx raises plain MsgException - that is
    a response, not a transport failure.
    """


class FirmwareException(BoschException):
    """Unsupported firmware version.

    Deliberately NOT a DeviceException: it describes the device, not a failed
    request, and consumers handle it separately from transport errors.
    """

    pass


class FailedAuthException(BoschException):
    """Failed auth.

    Deliberately NOT a DeviceException: consumers catch DeviceException around
    updates and discovery, and a wrong access key has to reach them so they can
    ask for credentials again instead of retrying forever.
    """
    pass


class UnknownDevice(BoschException):
    """Device model is not in the database.

    Deliberately NOT a DeviceException, for the same reason as
    FirmwareException.
    """

    pass


class ResponseException(BoschException):
    """
    When trying to connect to something what is not surely Bosch."""

    def __init__(self, response_info):
        self._status = False
        self._content_type = False
        if response_info:
            self._status = response_info.status if response_info.status else False
            self._content_type = response_info.content_type or False

    def __str__(self):
        if self._status == 200 and self._content_type != APP_JSON:
            return "Wrong content_type %s" % (self._content_type)
        return "Wrong status %s with content_type %s" % (
            self._status,
            self._content_type,
        )


class EncryptionException(BoschException):
    """Unable to decrypt."""
