class SubdomainMiddleware:
    """Tags request with subdomain info — single-domain mode (subdomain routing disabled)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Single domain mode: xeusai.com — routing handled by session state in index_view.
        # Re-enable subdomain detection here when multi-subdomain support is needed.
        request.is_app_subdomain = False
        return self.get_response(request)
