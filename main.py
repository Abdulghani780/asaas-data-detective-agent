"""FastAPI application entry point for ASAAS Data Detective Agent."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from config import get_settings
from database import Database
from modules.detective.router import router as detective_router
from modules.detective.service import DetectiveError
from modules.llm.router import router as llm_router
from modules.llm.service import LLMServiceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await Database.init()
    yield
    from modules.detective.service import detective_service

    await detective_service.agent.llm.aclose()


settings = get_settings()
app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    database: str


@app.middleware("http")
async def protect_local_app(request: Request, call_next):
    if request.url.hostname not in settings.app_allowed_hosts:
        return JSONResponse({"message": "اسم مضيف التطبيق غير مسموح به."}, status_code=400)
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"message": "افتح واجهة محقق البيانات لإرسال هذا الطلب."}, status_code=403)
    return await call_next(request)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"message": str(exc.detail)}, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    field = exc.errors()[0]["loc"][-1]
    messages = {
        "file": "اختر ملف CSV أو Excel ثم أعد الرفع.",
        "proposal_id": "اختر اقتراح تنظيف صالحًا.",
        "message": "اكتب رسالة بين حرف واحد و4,000 حرف.",
    }
    return JSONResponse(status_code=422, content={"message": messages.get(field, "تحقّق من المدخلات ثم أعد المحاولة.")})


def _domain_error_response(exc: DetectiveError | LLMServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"message": exc.message})


@app.exception_handler(DetectiveError)
async def detective_error_handler(_request: Request, exc: DetectiveError) -> JSONResponse:
    return _domain_error_response(exc)


@app.exception_handler(LLMServiceError)
async def llm_error_handler(_request: Request, exc: LLMServiceError) -> JSONResponse:
    return _domain_error_response(exc)


@app.exception_handler(Exception)
async def unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    logger.error("Request failed (%s)", type(exc).__name__)
    return JSONResponse({"message": "تعذّر إكمال الطلب. حاول مرة أخرى."}, status_code=500)


DIST_DIR = Path(__file__).parent / "ui" / "dist"

if (DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST_DIR / "assets"), name="ui-assets")


@app.get("/")
async def serve_ui() -> FileResponse:
    index = DIST_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(503, "الواجهة غير مبنية. ابنِ المشروع أولًا ثم افتح الصفحة مجددًا.")
    return FileResponse(index)


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    database = "ok"
    try:
        await Database.fetch_one("SELECT 1")
    except Exception as exc:
        database = "error"
        logger.warning("Health check database probe failed (%s)", type(exc).__name__)
    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        database=database,
    )


app.include_router(detective_router)
app.include_router(llm_router)


@app.get("/{asset_name:path}")
async def serve_root_asset(asset_name: str):
    if asset_name in {"theme-init.js", "logo-dark.png", "logo-light.png", "favicon.png"}:
        target = DIST_DIR / asset_name
        if target.is_file():
            return FileResponse(target)
    raise HTTPException(status_code=404, detail="غير موجود.")
