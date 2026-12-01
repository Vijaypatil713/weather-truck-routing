class ServiceError(Exception):
    """
    An expected failure (bad input, external API down, rate limit...).
    The API layer turns it into a JSON error response with `status`.
    """

    def __init__(self, message, status=502, code="service_error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
