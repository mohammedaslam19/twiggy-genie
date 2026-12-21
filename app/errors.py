"""One error type for every business rule, so REST and MCP report failures the same way."""

# HTTP status for each error code (anything not listed is a 400).
HTTP_STATUS = {
    "UNAUTHORIZED": 401,
    "INVALID_CREDENTIALS": 401,
    "EMAIL_TAKEN": 409,
    "RESTAURANT_NOT_FOUND": 404,
    "DISH_NOT_FOUND": 404,
    "ORDER_NOT_FOUND": 404,
    "CONVERSATION_NOT_FOUND": 404,
    "INVALID_DIET": 422,
    "UNKNOWN_CITY": 422,
    "INVALID_INPUT": 422,
    "RATE_LIMITED": 429,
}


class TwiggyError(Exception):
    def __init__(self, code: str, message: str, hint: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint

    @property
    def http_status(self) -> int:
        return HTTP_STATUS.get(self.code, 400)

    def envelope(self) -> dict:
        return {"ok": False, "error_code": self.code, "message": self.message, "hint": self.hint}
