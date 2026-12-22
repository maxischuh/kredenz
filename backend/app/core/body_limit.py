"""Bound ordinary JSON bodies; multipart imports enforce their streamed limits."""
from fastapi import HTTPException
from starlette.responses import JSONResponse


class BodyLimitMiddleware:
    def __init__(self, app, maximum: int = 1024*1024):
        self.app, self.maximum = app, maximum

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope.get('path','').startswith('/api/'):
            return await self.app(scope, receive, send)
        path = scope['path']
        if path.startswith('/api/v1/households/') and path.endswith('/imports'):
            return await self.app(scope, receive, send)
        detail = {'code':'REQUEST_LIMIT','field':None,'params':{'maximum':self.maximum},'message':'Request body exceeds the configured limit.'}
        headers = dict(scope.get('headers', []))
        try:
            length = int(headers.get(b'content-length', b'0'))
        except ValueError:
            length = 0
        if length > self.maximum:
            return await JSONResponse({'error':detail},status_code=413,headers={'Cache-Control':'no-store'})(scope,receive,send)
        total = 0
        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get('body',b''))
            if total > self.maximum:
                raise HTTPException(413, detail=detail)
            return message
        await self.app(scope, limited_receive, send)
