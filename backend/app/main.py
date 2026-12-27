from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.body_limit import BodyLimitMiddleware
from app.core.clock import utc_now
from app.core.errors import ErrorResponse
from app.modules.accounts.routes import router
from app.modules.demo.routes import router as demo_router
from app.modules.imports.routes import router as import_router
from app.modules.imports.web_fetch import fetch
from app.modules.recipes.routes import router as recipe_router
from app.modules.rounds.routes import router as round_router
from app.modules.plans.routes import router as plan_router, admin_needs_router, needs_router, production_router
from app.modules.nutrition.routes import router as nutrition_router
from app.modules.inventory.routes import router as inventory_router
from app.modules.shopping.routes import router as shopping_router
from app.modules.shopping.notifications import router as notification_router
from app.modules.planner.routes import router as planner_router
from app.modules.planner.cooking_routes import router as cooking_router
from app.modules.updates.routes import router as update_router
from app.core.config import Settings
from app.core.database import check_database, create_database_engine
from app.core.web import WebMiddleware


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


def create_app(settings: Settings | None = None, clock=utc_now) -> FastAPI:
    settings = settings or Settings()
    engine = create_database_engine(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        engine.dispose()

    app = FastAPI(title="Kredenz", version="0.1.0-beta.5", lifespan=lifespan,
                  openapi_url=None if settings.web_dir else '/openapi.json')
    app.state.database_engine = engine
    app.state.settings = settings
    app.state.clock = clock
    app.state.fetch = fetch
    app.include_router(router)
    app.include_router(import_router)
    app.include_router(recipe_router)
    app.include_router(round_router)
    app.include_router(plan_router)
    app.include_router(production_router)
    app.include_router(needs_router)
    app.include_router(admin_needs_router)
    app.include_router(demo_router)
    app.include_router(nutrition_router)
    app.include_router(inventory_router)
    app.include_router(shopping_router)
    app.include_router(notification_router)
    app.include_router(planner_router)
    app.include_router(cooking_router)
    app.include_router(update_router)
    app.add_middleware(BodyLimitMiddleware, maximum=settings.max_json_bytes)

    @app.middleware('http')
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    if settings.web_dir:
        app.add_middleware(WebMiddleware, directory=settings.web_dir)

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        detail = error.detail if isinstance(error.detail, dict) else {
            'code': 'HTTP_ERROR', 'field': None, 'params': {}, 'message': 'The request could not be completed.'}
        return JSONResponse(status_code=error.status_code, content={'error': detail})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        locations=[item['loc'] for item in error.errors()]
        code,field='INVALID_INPUT',None
        if request.method=='PATCH' and request.url.path=='/api/v1/me':
            code,field='INVALID_LANGUAGE','ui_language'
        elif any('servings' in location for location in locations):
            code,field='INVALID_SERVINGS','overrides.servings'
        elif any('portions' in location for location in locations):
            code,field='INVALID_PORTIONS','diners.portions'
        elif any(any(metric in location for metric in ('kcal','protein_g','fibre_g','carbs_g','fat_g','basis_g')) for location in locations):
            code,field='INVALID_NUTRIENT','nutrients'
        elif any('week_start' in location for location in locations):
            code,field='INVALID_WEEK_START','week_start'
        return JSONResponse(status_code=422,content={'error':{'code':code,'field':field,'params':{},'message':'Check the entered values.'}})

    @app.exception_handler(IntegrityError)
    async def integrity_error(request, error):
        return JSONResponse(status_code=409, content={'error': {
            'code': 'CONFLICT', 'field': None, 'params': {}, 'message': 'The change conflicts with the current state.'}})

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, error):
        return JSONResponse(status_code=503, content={'error': {
            'code': 'DATABASE_UNAVAILABLE', 'field': None, 'params': {}, 'message': 'The database is currently unavailable.'}})

    @app.get("/api/v1/health/live", response_model=HealthResponse)
    def live() -> HealthResponse:
        return HealthResponse()

    @app.get(
        "/api/v1/health/ready",
        response_model=HealthResponse,
        responses={503: {"model": ErrorResponse}},
    )
    def ready():
        try:
            check_database(engine)
        except SQLAlchemyError:
            return JSONResponse(
                status_code=503,
                content={"error": {
                    "code": "DATABASE_UNAVAILABLE",
                    "field": None,
                    "params": {},
                    "message": "The database is currently unavailable.",
                }},
            )
        return HealthResponse()

    return app


app = create_app()
