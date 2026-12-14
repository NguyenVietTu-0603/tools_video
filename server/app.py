from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path

from typing import Annotated, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from fastapi.staticfiles import StaticFiles

import config
import admin_store
import gemini
import elevenlabs
import kling as provider
from pipeline import RunStore, execute, list_runs

app = FastAPI(title="Studio factory", docs_url=None, redoc_url=None)
_bearer = HTTPBearer(auto_error=False)
_threads: dict[str, threading.Thread] = {}
_STATIC = config.ROOT / "static"
_STATIC.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")


def _extract_token(
    cred: HTTPAuthorizationCredentials | None,
    x_studio_token: str | None,
    authorization: str | None,
) -> str:
    token = ""
    if cred and cred.credentials:
        token = cred.credentials
    elif x_studio_token:
        token = x_studio_token
    elif authorization:
        raw = authorization.strip()
        token = raw[7:].strip() if raw.lower().startswith("bearer ") else raw
    return token.strip()


def _ident_from_upload(uf: UploadFile) -> str:
    field = uf.headers.get("content-disposition") or ""
    m = re.search(r'name="([^"]+)"', field)
    fname = Path(uf.filename or "bin").name
    if "__" in fname:
        return fname.split("__")[0]
    if m and m.group(1) != "files":
        return m.group(1)
    return fname.split("__")[0]


async def _save_inbox(raw_dir: Path, uploads: list[UploadFile]) -> dict:
    raw_dir.mkdir(parents=True, exist_ok=True)
    grouped: dict = {}
    for uf in uploads:
        ident = re.sub(r"[^\w\-]+", "_", _ident_from_upload(uf))[:40] or "file"
        ext = Path(uf.filename or "x.jpg").suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".mp4"}:
            ext = ".jpg"
        n = len(grouped.get(ident) or [])
        dest = raw_dir / f"{ident}_{n}{ext}"
        dest.write_bytes(await uf.read())
        grouped.setdefault(ident, []).append(dest)
    return grouped


def client_auth(
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
    x_studio_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> dict:
    token = _extract_token(cred, x_studio_token, authorization)
    client = admin_store.authenticate_client(token) if token else None
    if not client:
        raise HTTPException(401, "Sai key client — phải trùng key đã lưu trên Sổ xưởng")
    return client


def auth(client: dict = Depends(client_auth)) -> dict:
    if not client.get("providerKeyId"):
        raise HTTPException(403, "Key client chưa được gắn key API bên thứ ba đang hoạt động")
    if not admin_store.get_provider_secret(client["providerKeyId"]):
        raise HTTPException(403, "Key API bên thứ ba đã bị thu hồi hoặc không còn hoạt động")
    return client


@app.post("/v1/assistant/ideas")
def assistant_ideas(
    body: gemini.IdeaRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.generate_ideas(body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/storyboard")
def assistant_storyboard(
    body: gemini.StoryboardRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.generate_storyboard(body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/production/concepts")
def assistant_production_concepts(
    body: gemini.ProductionConceptRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.generate_production_concepts(body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/production/script")
def assistant_production_script(
    body: gemini.ProductionScriptRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.generate_production_script(body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/production/script/edit")
def assistant_production_script_edit(
    body: gemini.ProductionScriptEditRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.generate_production_script_edit(body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/production/script/optimize")
def assistant_production_script_optimize(
    body: gemini.ProductionScriptOptimizeRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.optimize_production_script(body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/production/reference/analyze")
def assistant_production_reference_analyze(
    body: gemini.ProductionReferenceImageRequest,
    _: dict = Depends(client_auth),
):
    raise HTTPException(
        410,
        "Phân tích ảnh bằng Gemini đã bị loại bỏ. Dùng phân tích thủ công trong tools.",
    )


@app.post("/v1/assistant/production/reference/synthesize")
def assistant_production_reference_synthesize(
    body: gemini.ProductionReferenceSynthesisRequest,
    _: dict = Depends(client_auth),
):
    raise HTTPException(
        410,
        "Tổng hợp ảnh bằng Gemini đã bị loại bỏ. Kết quả được tổng hợp cục bộ trong tools.",
    )


@app.post("/v1/assistant/production/bible/{document_id}/generate")
def assistant_production_bible_generate(
    document_id: str,
    body: gemini.ProductionBibleRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.generate_production_bible(document_id, body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/production/bible/{document_id}/item/regenerate")
def assistant_production_bible_item_regenerate(
    document_id: str,
    body: gemini.ProductionBibleItemRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.regenerate_production_bible_item(document_id, body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/production/shots/plan")
def assistant_production_shots_plan(
    body: gemini.ProductionShotPlanRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.generate_production_shot_plan(body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/assistant/production/shots/regenerate")
def assistant_production_shots_regenerate(
    body: gemini.ProductionShotRegenerateRequest,
    _: dict = Depends(client_auth),
):
    try:
        return gemini.regenerate_production_shot(body)
    except gemini.GeminiNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except gemini.GeminiAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except gemini.GeminiOutputError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/v1/voice/synthesize")
def voice_synthesize(
    body: elevenlabs.TTSRequest,
    _: dict = Depends(client_auth),
):
    try:
        audio, metadata = elevenlabs.synthesize(body)
    except elevenlabs.ElevenLabsNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except elevenlabs.ElevenLabsAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    headers = {
        "X-Voice-Metadata": json.dumps(metadata, ensure_ascii=False),
        "Content-Disposition": 'inline; filename="voice.mp3"',
    }
    return Response(content=audio, media_type="audio/mpeg", headers=headers)


@app.get("/v1/voice/list")
def voice_list(_: dict = Depends(client_auth)):
    try:
        return {"voices": elevenlabs.list_voices()}
    except elevenlabs.ElevenLabsNotConfigured as exc:
        raise HTTPException(503, str(exc)) from exc
    except elevenlabs.ElevenLabsAPIError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


def require_admin(request: Request) -> None:
    if not admin_store.valid_session(request.cookies.get("studio_admin_session")):
        raise HTTPException(401, "Vui lòng đăng nhập quản trị")


def _client_owns_run(store: RunStore, client_key_id: int) -> bool:
    owner = store.state.get("clientKeyId")
    if owner is None:
        return admin_store.is_legacy_client(client_key_id)
    return owner == client_key_id


def _launch_run(
    store: RunStore, cfg: dict, grouped: dict, client_key_id: int, provider_key_id: int,
) -> None:
    def work():
        try:
            with provider.use_context(client_key_id, provider_key_id, store.id):
                execute(store, cfg, grouped)
        except Exception as e:
            store.load()
            if store.state.get("status") not in {"needs_edit"}:
                store.state["status"] = "failed"
                message = str(e)[:240] if isinstance(e, ValueError) else (
                    "lượt dừng — cần sửa prompt hoặc ảnh"
                )
                store.public(message)
                store.internal(repr(e))
                store.save()

    t = threading.Thread(target=work, daemon=True)
    t.start()
    _threads[store.id] = t


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    return JSONResponse(status_code=500, content={"detail": str(exc)[:400]})


@app.get("/v1/catalog")
def catalog(_: None = Depends(auth)):
    try:
        return provider.video_catalog()
    except Exception as e:
        raise HTTPException(502, f"Không lấy được bảng giá: {e}") from e


@app.get("/health")
def health():
    ready = admin_store.has_active_provider() and admin_store.has_active_client()
    return {
        "ok": True,
        "ready": ready,
        "setupNeeded": admin_store.setup_needed(),
    }


def _cookie_secure(request: Request) -> bool:
    """Cookie admin chỉ đánh dấu Secure khi thật sự truy cập qua HTTPS."""
    if config.PUBLIC_URL.startswith("https://"):
        return True
    forwarded = request.headers.get("x-forwarded-proto", "")
    return forwarded.split(",")[0].strip() == "https" or request.url.scheme == "https"


@app.post("/v1/runs")
async def create_run(
    files: Optional[list[UploadFile]] = File(default=None),
    client: dict = Depends(auth),
    config_body: Annotated[str, Form(alias="config")] = ...,
):
    try:
        cfg = json.loads(config_body)
    except json.JSONDecodeError:
        raise HTTPException(400, "config không phải JSON")
    files = files or []
    run_id = uuid.uuid4().hex[:12]
    store = RunStore(run_id)
    store.state["clientKeyId"] = client["id"]
    store.state["providerKeyId"] = client["providerKeyId"]
    grouped = await _save_inbox(store.dir / "inbox", files)
    store.state["inbox"] = {k: [str(p) for p in v] for k, v in grouped.items()}
    store.state["lastConfig"] = cfg
    store.save()

    _launch_run(store, cfg, grouped, client["id"], client["providerKeyId"])
    return {"id": run_id, "status": "queued"}


def _reconcile_orphan_run(store: RunStore) -> bool:
    """Cập nhật run bị mồ côi (server khởi động lại khi job còn chạy) từ provider."""
    state = store.state
    if state.get("status") not in {"running", "queued"}:
        return False
    thread = _threads.get(store.id)
    if thread is not None and thread.is_alive():
        return False
    jid = state.get("providerJobId")
    provider_key_id = state.get("providerKeyId")
    if not jid or provider_key_id is None:
        return False
    try:
        with provider.use_provider_key(provider_key_id):
            job = provider.get_job(int(jid))
    except Exception:
        return False
    status = job.get("status") or ""
    if status not in provider.TERMINAL:
        state["step"] = "đang xử lý"
        store.save()
        return True
    if status == "success":
        cfg = state.get("config") or {}
        if cfg.get("taskType") == "storyboard_image":
            dest = store.dir / "storyboard" / "storyboard.png"
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                with provider.use_provider_key(provider_key_id):
                    provider.download(provider.image_url(int(jid)), dest)
            except Exception:
                return False
            state["files"]["storyboard_image"] = str(dest)
        else:
            dest = store.dir / "shot_01" / "video.mp4"
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                with provider.use_provider_key(provider_key_id):
                    provider.download(provider.video_url(int(jid)), dest)
            except Exception:
                return False
            state["files"]["shot1_video"] = str(dest)
        state["status"] = "success"
        state["step"] = "Hoàn tất"
        store.public("Đã khôi phục kết quả từ provider sau khi khởi động lại.")
        store.save()
        return True
    code = job.get("errorCode") or status or "failed"
    state["status"] = "needs_edit"
    state["pause"] = {"kind": "video", "reason": "Cần sửa prompt hoặc ảnh"}
    state["step"] = "Cần sửa prompt hoặc ảnh"
    store.public("Job trên provider thất bại — cần sửa prompt hoặc ảnh.")
    store.internal(f"reconcile providerJob={jid} status={status} errorCode={code}")
    store.save()
    return True


@app.get("/v1/runs/{run_id}")
def get_run(run_id: str, client: dict = Depends(auth)):
    store = RunStore(run_id)
    if not store.path.is_file():
        raise HTTPException(404, "not found")
    store.load()
    if not _client_owns_run(store, client["id"]):
        raise HTTPException(404, "not found")
    _reconcile_orphan_run(store)
    return store.client_view()


@app.get("/v1/runs/{run_id}/files/{name}")
def get_file(run_id: str, name: str, client: dict = Depends(auth)):
    store = RunStore(run_id)
    if not store.path.is_file():
        raise HTTPException(404, "not found")
    store.load()
    if not _client_owns_run(store, client["id"]):
        raise HTTPException(404, "not found")
    files = store.state.get("files") or {}
    path = files.get(name)
    if not path:
        raise HTTPException(404, "file not found")
    p = Path(path)
    if not p.is_file():
        raise HTTPException(404, "file missing")
    media = "video/mp4" if p.suffix.lower() == ".mp4" else "image/png"
    return FileResponse(p, media_type=media, filename=p.name)


@app.post("/v1/runs/{run_id}/resume")
async def resume_run(
    run_id: str,
    files: Optional[list[UploadFile]] = File(default=None),
    client: dict = Depends(auth),
    config_body: Annotated[str, Form(alias="config")] = "{}",
):
    store = RunStore(run_id)
    if not store.path.is_file():
        raise HTTPException(404, "not found")
    store.load()
    if not _client_owns_run(store, client["id"]):
        raise HTTPException(404, "not found")
    store.state["clientKeyId"] = client["id"]
    store.state["providerKeyId"] = client["providerKeyId"]
    files = files or []
    cfg = store.state.get("lastConfig") or json.loads(config_body)
    if config_body and config_body != "{}":
        try:
            patch = json.loads(config_body)
            cfg.update(patch)
        except json.JSONDecodeError:
            raise HTTPException(400, "config")
    grouped = {k: [Path(x) for x in v] for k, v in (store.state.get("inbox") or {}).items()}
    extra = await _save_inbox(store.dir / "inbox", files)
    for k, v in extra.items():
        grouped.setdefault(k, []).extend(v)
    store.state["status"] = "queued"
    store.state["pause"] = None
    store.save()

    _launch_run(store, cfg, grouped, client["id"], client["providerKeyId"])
    return store.client_view()


@app.get("/admin")
def admin_page():
    page = _STATIC / "admin.html"
    if not page.is_file():
        raise HTTPException(404, "thiếu static/admin.html")
    return FileResponse(page, media_type="text/html")


@app.get("/admin/api/overview")
def admin_overview(_: None = Depends(require_admin)):
    wallet = None
    sysst = None
    werr = None
    provider_keys = admin_store.list_provider_keys()
    try:
        active = next((key for key in provider_keys if key["active"]), None)
        if active:
            with provider.use_provider_key(active["id"]):
                wallet = provider.wallet()
    except Exception as e:
        werr = str(e)
    try:
        sysst = provider.system_status()
    except Exception:
        sysst = None
    usage = admin_store.list_runs_usage()
    runs = list_runs()
    runs_by_client: dict[int, list[dict]] = {}
    for run in runs:
        run["usage"] = usage.get(run["id"], {})
        store = RunStore(run["id"])
        store.load()
        client_id = store.state.get("clientKeyId")
        if client_id is not None:
            runs_by_client.setdefault(client_id, []).append(run)
    for client_runs in runs_by_client.values():
        client_runs.sort(key=lambda item: item.get("createdAt") or "", reverse=True)
    client_keys = admin_store.list_client_keys()
    for client in client_keys:
        related = runs_by_client.get(client["id"], [])
        client["activeRuns"] = [
            {"id": run["id"], "status": run["status"], "step": run["step"]}
            for run in related if run["status"] in {"queued", "running"}
        ]
        client["recentRuns"] = [
            {
                "id": run["id"], "status": run["status"], "step": run["step"],
                "createdAt": run["createdAt"],
            }
            for run in related[:5]
        ]
    return {
        "ready": admin_store.has_active_provider() and admin_store.has_active_client(),
        "videoPriceVnd": config.VIDEO_PRICE_VND,
        "wallet": wallet,
        "walletError": werr,
        "system": sysst,
        "runs": runs,
        "clientKeys": client_keys,
        "providerKeys": provider_keys,
    }


@app.get("/admin/api/runs/{run_id}")
def admin_run(run_id: str, _: None = Depends(require_admin)):
    store = RunStore(run_id)
    if not store.path.is_file():
        raise HTTPException(404, "not found")
    store.load()
    result = store.admin_view()
    result["usage"] = admin_store.get_usage(run_id)
    return result


@app.get("/admin/api/setup")
def admin_setup_state():
    return {
        "setupNeeded": admin_store.setup_needed(),
        "hasProviderKey": admin_store.has_active_provider(),
    }


class AdminBootstrapBody(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=12, max_length=256)


class AdminLoginBody(BaseModel):
    username: str
    password: str


@app.post("/admin/api/bootstrap")
def admin_bootstrap(body: AdminBootstrapBody, request: Request, response: Response):
    try:
        admin_store.create_admin(body.username.strip(), body.password)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    session = admin_store.create_session()
    response.set_cookie(
        "studio_admin_session", session, httponly=True, samesite="strict",
        secure=_cookie_secure(request),
        max_age=admin_store.SESSION_HOURS * 3600, path="/admin",
    )
    return {"ok": True}


@app.post("/admin/api/login")
def admin_login(body: AdminLoginBody, request: Request, response: Response):
    if not admin_store.verify_admin(body.username.strip(), body.password):
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    session = admin_store.create_session()
    response.set_cookie(
        "studio_admin_session", session, httponly=True, samesite="strict",
        secure=_cookie_secure(request),
        max_age=admin_store.SESSION_HOURS * 3600, path="/admin",
    )
    return {"ok": True}


@app.post("/admin/api/logout")
def admin_logout(request: Request, response: Response):
    admin_store.delete_session(request.cookies.get("studio_admin_session"))
    response.delete_cookie("studio_admin_session", path="/admin")
    return {"ok": True}


class ClientKeyCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    providerKeyId: int


class ClientKeyUpdateBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    providerKeyId: int | None = None
    active: bool


class ProviderKeyBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    apiKey: str | None = None
    active: bool = True


@app.get("/admin/api/client-keys")
def admin_client_keys(_: None = Depends(require_admin)):
    return {"items": admin_store.list_client_keys()}


@app.post("/admin/api/client-keys")
def admin_create_client_key(
    body: ClientKeyCreateBody, _: None = Depends(require_admin),
):
    try:
        item, token = admin_store.create_client_key(
            body.name.strip(), body.providerKeyId,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"item": item, "clientKey": token}


@app.patch("/admin/api/client-keys/{key_id}")
def admin_update_client_key(
    key_id: int, body: ClientKeyUpdateBody, _: None = Depends(require_admin),
):
    try:
        item = admin_store.update_client_key(
            key_id, name=body.name.strip(), provider_key_id=body.providerKeyId,
            active=body.active,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not item:
        raise HTTPException(404, "Không tìm thấy key client")
    return {"item": item}


@app.get("/admin/api/provider-keys")
def admin_provider_keys(_: None = Depends(require_admin)):
    return {"items": admin_store.list_provider_keys()}


@app.post("/admin/api/provider-keys")
def admin_create_provider_key(
    body: ProviderKeyBody, _: None = Depends(require_admin),
):
    api_key = (body.apiKey or "").strip()
    if not api_key:
        raise HTTPException(400, "Cần nhập key API")
    return {"item": admin_store.create_provider_key(body.name.strip(), api_key)}


@app.patch("/admin/api/provider-keys/{key_id}")
def admin_update_provider_key(
    key_id: int, body: ProviderKeyBody, _: None = Depends(require_admin),
):
    item = admin_store.update_provider_key(
        key_id, name=body.name.strip(),
        api_key=(body.apiKey or "").strip() or None,
        active=body.active,
    )
    if not item:
        raise HTTPException(404, "Không tìm thấy key API")
    return {"item": item}
