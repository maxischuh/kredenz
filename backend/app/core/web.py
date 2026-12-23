"""Serve the built interface beside the API, so one process answers everything on one origin."""
import mimetypes

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import PlainTextResponse
from starlette.staticfiles import StaticFiles

mimetypes.add_type('font/woff2', '.woff2')

SECURITY_HEADERS = {
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'Referrer-Policy': 'same-origin',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
    'Content-Security-Policy': (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
        "worker-src 'self'; manifest-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; "
        "form-action 'self'"),
}
# These responses carry the CSRF token; never compress a secret (BREACH).
UNCOMPRESSED = {'/api/v1/me', '/api/v1/sessions'}


class Interface(StaticFiles):
    async def get_response(self, path, scope):
        # Vite puts a content hash in every asset name, so a cached copy never goes stale.
        asset = path.startswith('assets/')
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or asset:
                return PlainTextResponse(error.detail, error.status_code, error.headers)
            response = await super().get_response('index.html', scope)
        response.headers['Cache-Control'] = 'max-age=31536000' if asset else 'no-cache'
        return response


class WebMiddleware:
    def __init__(self, app, directory):
        self.app = app
        self.compressed = GZipMiddleware(app, minimum_size=1024, compresslevel=6)
        self.interface = GZipMiddleware(Interface(directory=directory), minimum_size=1024, compresslevel=6)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)

        async def send_secured(message):
            if message['type'] == 'http.response.start':
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
            await send(message)

        path = scope['path']
        if path != '/api' and not path.startswith('/api/'):
            app = self.interface
        elif path in UNCOMPRESSED:
            app = self.app
        else:
            app = self.compressed
        await app(scope, receive, send_secured)
