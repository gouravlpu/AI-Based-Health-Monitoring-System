"""
Middleware to disable CSRF for API endpoints (JWT-authenticated).
"""


class DisableCSRFForAPI:
    """Exempt /api/ paths from CSRF checks for JWT authentication."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith('/api/'):
            request._dont_enforce_csrf_checks = True
        return self.get_response(request)
