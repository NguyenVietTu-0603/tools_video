from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import kling
from config import DATA_DIR, JOB_WAIT_SEC, MAX_RETRY, VIDEO_PRICE_VND

PUBLIC_BUSY = "đang xử lý"
PUBLIC_NEED_EDIT = "cần sửa prompt hoặc ảnh"
PUBLIC_POLICY = "nội dung không được chấp nhận"
PUBLIC_OK = "xong"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class RunStore:
    def __init__(self, run_id: str):
        self.id = run_id
        self.dir = DATA_DIR / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "state.json"
        self.state: dict[str, Any] = {
            "id": run_id,
            "status": "queued",
            "step": "",
            "publicLog": [],
            "internalLog": [],
            "shots": [],
            "files": {},
            "pause": None,
            "createdAt": _now(),
        }

    def load(self) -> None:
        if self.path.is_file():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))

    def save(self) -> None:
        self.path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")

    def public(self, msg: str) -> None:
        self.state["publicLog"].append({"t": _now(), "m": msg})
        self.save()

    def internal(self, msg: str) -> None:
        self.state["internalLog"].append({"t": _now(), "m": msg})
        self.save()

    def client_view(self) -> dict:
        s = self.state
        return {
            "id": s["id"],
            "status": s["status"],
            "step": s.get("step") or "",
            "log": [x["m"] for x in s.get("publicLog") or []],
            "files": s.get("files") or {},
            "pause": s.get("pause"),
        }

    def admin_view(self) -> dict:
        s = dict(self.state)
        return s


def _files_for(files: dict[str, list[Path]], prefix: str) -> list[Path]:
    out: list[Path] = []
    for k, v in files.items():
        if k == prefix or k.startswith(prefix + "_"):
            out.extend(v)
    return out


def _start_for_shot(
    files: dict[str, list[Path]],
    start_spec: dict,
    shot_index: int,
    prev_end: Path | None,
) -> tuple[str, list[Path]]:
    if shot_index > 0:
        return "keep", [prev_end] if prev_end else []
    uploaded = _files_for(files, "s1_start") or files.get("shot1_start") or []
    return start_spec.get("mode") or "keep", uploaded


def list_runs() -> list[dict]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for d in sorted(DATA_DIR.iterdir(), reverse=True):
        p = d / "state.json"
        if not p.is_file():
            continue
        try:
            s = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        rows.append({
            "id": s.get("id") or d.name,
            "status": s.get("status"),
            "step": s.get("step"),
            "createdAt": s.get("createdAt"),
            "files": list((s.get("files") or {}).keys()),
        })
    return rows


def _map_resolution(raw: str) -> str:
    v = (raw or "").strip().lower()
    if v in {"cao", "1080p", "1080"}:
        return "1080p"
    if v in {"4k"}:
        return "4k"
    if v in {"480p", "480"}:
        return "480p"
    return "720p"


def _duration(raw: Any) -> int:
    if isinstance(raw, (int, float)):
        return 10 if int(raw) >= 10 else 5
    s = str(raw or "5").lower().replace("s", "")
    try:
        return 10 if int(s) >= 10 else 5
    except ValueError:
        return 5


def _video_settings(cfg: dict) -> dict:
    return {
        "model": str(cfg.get("model") or "2.6").split(" — ")[0].strip(),
        "durationSeconds": _duration(cfg.get("duration") or cfg.get("durationSeconds")),
        "aspectRatio": cfg.get("aspectRatio") or cfg.get("aspect") or "16:9",
        "resolution": _map_resolution(str(cfg.get("resolution") or "720p")),
        "audio": False,
    }


def _pick_video_rule(
    wanted: dict,
    want_tail: bool,
    want_text: bool = False,
    strict_model: bool = False,
) -> tuple[dict, bool]:
    """Trả (settings, dùng_ảnh_cuối). Khớp bảng giá; không có SKU ảnh cuối thì video chỉ ảnh đầu."""
    rows = kling.prices()
    rules = [
        r for r in rows
        if r.get("enabled")
        and (
            (
                r.get("operation") == "text-to-video"
                or r.get("textToVideo")
            )
            if want_text
            else r.get("operation") in {"image-to-video", "omni-reference"}
        )
        and not r.get("motionControl")
        and not r.get("audio")
    ]
    dur = int(wanted.get("durationSeconds") or 5)
    res = str(wanted.get("resolution") or "720p")
    aspect = str(wanted.get("aspectRatio") or "16:9")
    model = str(wanted.get("model") or "2.6")
    same = [r for r in rules if str(r.get("model") or "") == model]
    if same:
        rules = same
    elif strict_model:
        operation = "tạo video từ prompt" if want_text else "tạo video từ ảnh"
        raise ValueError(f"Model {model} không hỗ trợ {operation}")
    if strict_model:
        rules = [
            rule for rule in rules
            if int(rule.get("durationSeconds") or 0) == dur
            and str(rule.get("resolution") or "720p") == res
            and (rule.get("aspectRatio") in (None, "*", aspect))
            and bool(rule.get("tailImage")) == want_tail
        ]
        if not rules:
            raise ValueError(
                f"Không có mức giá hỗ trợ model {model}, {dur}s, {res}, "
                f"{aspect} và ảnh cuối={want_tail}"
            )

    def score(r: dict, tail: bool) -> int:
        s = 0
        if str(r.get("model") or "") == str(wanted.get("model") or ""):
            s += 80
        if bool(r.get("tailImage")) == tail:
            s += 50
        if int(r.get("durationSeconds") or 0) == dur:
            s += 20
        if (r.get("resolution") or "") == res:
            s += 15
        elif (r.get("resolution") or "") == "720p":
            s += 5
        ar = r.get("aspectRatio") or "*"
        if ar in ("*", aspect):
            s += 10
        return s

    use_tail = want_tail
    pool = [r for r in rules if r.get("tailImage")] if want_tail else rules
    if want_tail and not pool:
        use_tail = False
        pool = rules
    if not pool:
        pool = rules
    if not pool:
        if want_text:
            raise ValueError(f"Model {model} không hỗ trợ tạo video từ prompt")
        return wanted, False
    best = max(pool, key=lambda r: score(r, use_tail))
    settings = {
        "model": str(best.get("model") or wanted.get("model") or "2.6"),
        "durationSeconds": int(best.get("durationSeconds") or dur),
        "aspectRatio": aspect if (best.get("aspectRatio") in (None, "*", aspect)) else (best.get("aspectRatio") or aspect),
        "resolution": str(best.get("resolution") or res),
        "audio": False,
    }
    use_tail = bool(best.get("tailImage")) and want_tail
    return settings, use_tail


_VIDEO_MODES = {
    "text_to_video",
    "image_to_video",
    "start_end_to_video",
    "edit_start_end_to_video",
}


def _execute_single_video(store: RunStore, cfg: dict, files: dict[str, list[Path]]) -> None:
    if cfg.get("taskType") == "storyboard_image":
        _execute_storyboard_image(store, cfg, files)
        return
    mode = cfg.get("videoMode")
    if mode not in _VIDEO_MODES:
        raise ValueError("Chế độ tạo video không hợp lệ")
    shot = (cfg.get("shots") or [{}])[0]
    prompt = str(shot.get("videoPrompt") or shot.get("video_prompt") or "").strip()
    if not prompt:
        raise ValueError("Nhập prompt video trước khi chạy")

    wants_start = mode != "text_to_video"
    wants_end = mode in {"start_end_to_video", "edit_start_end_to_video"}
    edit_frames = mode == "edit_start_end_to_video"
    shot_dir = store.dir / "shot_01"
    shot_dir.mkdir(exist_ok=True)
    start_spec = shot.get("start") or {}
    end_spec = shot.get("end") or {}
    start_paths = _files_for(files, "s1_start") or files.get("shot1_start") or []
    end_paths = _files_for(files, "s1_end") or files.get("shot1_end") or []
    if wants_start and not start_paths:
        raise ValueError("Chọn ảnh tham chiếu đầu vào")
    if wants_end and not end_paths:
        raise ValueError("Chọn ảnh tham chiếu cuối")
    if edit_frames and not str(start_spec.get("prompt") or "").strip():
        raise ValueError("Thiếu prompt chỉnh ảnh đầu")
    if edit_frames and not str(end_spec.get("prompt") or "").strip():
        raise ValueError("Thiếu prompt chỉnh ảnh cuối")

    wanted = _video_settings(cfg)
    shot_model = shot.get("model") or cfg.get("model") or wanted.get("model")
    wanted["model"] = str(shot_model or "2.6").split(" — ")[0].strip()
    settings, use_tail = _pick_video_rule(
        wanted,
        wants_end,
        want_text=mode == "text_to_video",
        strict_model=True,
    )
    if wants_end and not use_tail:
        raise ValueError(f"Model {wanted.get('model')} không hỗ trợ ảnh cuối")
    start_path = end_path = None
    if wants_start:
        start_path = shot_dir / "start.png"
        _materialize_frame(
            store, "generate" if edit_frames else start_spec.get("mode") or "keep",
            start_paths, start_spec.get("prompt") or "", start_path, "shot1-start",
        )
    if wants_end:
        end_path = shot_dir / "end.png"
        _materialize_frame(
            store, "generate" if edit_frames else end_spec.get("mode") or "keep",
            end_paths, end_spec.get("prompt") or "", end_path, "shot1-end",
        )
    start_key = kling.upload_path(start_path) if start_path else None
    end_key = kling.upload_path(end_path) if end_path and use_tail else None

    def make_video():
        body = {"prompt": prompt, "settings": settings}
        qbody = {"settings": settings}
        if mode == "text_to_video":
            qbody["textToVideo"] = True
            qbody["imageCount"] = 1
        else:
            body["imageKeys"] = [start_key]
            qbody["imageCount"] = 1
        if use_tail:
            body["endFrameKey"] = end_key
            qbody["tailImage"] = True
        return body, qbody

    def dl_video(jid: int, dest: Path):
        kling.download(kling.video_url(jid), dest)

    mp4 = shot_dir / "video.mp4"
    _run_job_with_retry(
        store, "video", make_video, dl_video, mp4,
        allow_tail_fallback=not wants_end,
    )
    if start_path:
        store.state["files"]["shot1_start"] = str(start_path)
    if end_path:
        store.state["files"]["shot1_end"] = str(end_path)
    store.state["files"]["shot1_video"] = str(mp4)
    store.state["status"] = "success"
    store.state["step"] = PUBLIC_OK
    store.public(PUBLIC_OK)
    store.save()


def _execute_storyboard_image(
    store: RunStore,
    cfg: dict,
    files: dict[str, list[Path]],
) -> None:
    prompt = str(cfg.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("Nhập prompt tạo ảnh storyboard trước khi chạy")
    references: list[Path] = []
    for key in sorted(files):
        references.extend(files[key])
    shot_dir = store.dir / "storyboard"
    shot_dir.mkdir(exist_ok=True)
    settings = cfg.get("settings") if isinstance(cfg.get("settings"), dict) else {}
    key = str(uuid.uuid4())
    store.internal(f"storyboard idempotency={key}")
    store.save()

    jid, used = kling.generate_image(
        prompt, settings=settings, image_paths=references, idempotency=key,
    )
    store.internal(f"storyboard providerJob={jid} model={used.get('model')}")
    store.state["step"] = PUBLIC_BUSY
    store.public(f"storyboard: {PUBLIC_BUSY}")

    def tick(status, eta):
        extra = f" (~{int(eta) // 1000}s)" if eta else ""
        store.public(f"storyboard: {PUBLIC_BUSY}{extra}")

    job = kling.wait_job(jid, JOB_WAIT_SEC, on_tick=tick)
    status = job.get("status")
    code = job.get("errorCode") or ""
    store.internal(f"storyboard status={status} errorCode={code}")
    if status != "success":
        store.state["status"] = "needs_edit" if code in kling.NO_RETRY_JOB else "failed"
        store.state["pause"] = {"kind": "storyboard", "reason": PUBLIC_NEED_EDIT}
        store.public(PUBLIC_POLICY if code == "POLICY_VIOLATION_NO_REFUND" else PUBLIC_NEED_EDIT)
        store.save()
        raise kling.KlingError(422, code or status or "failed", code or "storyboard failed")
    dest = shot_dir / "storyboard.png"
    kling.download(kling.image_url(jid), dest)
    store.state["files"]["storyboard_image"] = str(dest)
    store.state["providerJobId"] = jid
    store.state["settings"] = used
    store.state["status"] = "success"
    store.state["step"] = PUBLIC_OK
    store.public(PUBLIC_OK)
    store.save()


def _copy_keep(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def _ffmpeg_concat(videos: list[Path], out: Path) -> None:
    lst = out.parent / "concat.txt"
    lines = []
    for p in videos:
        escaped = str(p.resolve()).replace("\\", "/").replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", str(lst), "-c", "copy", str(out),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def _run_job_with_retry(
    store: RunStore,
    kind: str,
    make_payload: Callable[[], tuple[dict, dict]],
    wait_download: Callable[[int, Path], None],
    dest: Path,
    allow_tail_fallback: bool = True,
) -> None:
    last_err = "failed"
    for attempt in range(MAX_RETRY + 1):
        payload, quote_body = make_payload()
        try:
            q = kling.quote(quote_body)
        except kling.KlingError as e:
            if (
                allow_tail_fallback
                and e.code == "NO_PRICE_RULE"
                and quote_body.get("tailImage")
            ):
                quote_body = dict(quote_body)
                quote_body.pop("tailImage", None)
                payload = dict(payload)
                payload.pop("endFrameKey", None)
                store.internal(f"{kind} NO_PRICE_RULE tail → thử không ảnh cuối")
                store.public("Không có mức giá ảnh cuối — chạy video từ ảnh đầu.")
                q = kling.quote(quote_body)
            else:
                raise
        payload["expectedTotal"] = q.get("totalAmount")
        key = str(uuid.uuid4())
        store.internal(f"{kind} idempotency={key} attempt={attempt + 1}")
        store.save()
        try:
            batch = kling.create_batch(payload, key)
        except kling.KlingError as e:
            if e.code == "PRICE_CHANGED":
                payload["expectedTotal"] = (e.message and 0) or payload.get("expectedTotal")
                raise
            raise
        jobs = batch.get("jobs") or []
        if not jobs:
            raise kling.KlingError(500, "NO_JOB", "batch empty")
        jid = jobs[0]["id"]
        store.state["providerJobId"] = jid
        store.save()
        store.internal(f"{kind} providerJob={jid}")

        def tick(status, eta):
            store.state["step"] = PUBLIC_BUSY
            extra = ""
            if eta:
                extra = f" (~{int(eta) // 1000}s)"
            store.public(f"{kind}: {PUBLIC_BUSY}{extra}")

        job = kling.wait_job(jid, JOB_WAIT_SEC, on_tick=tick)
        status = job.get("status")
        code = job.get("errorCode") or ""
        store.internal(f"{kind} status={status} errorCode={code}")
        if status == "success":
            if kind.startswith("video"):
                kling.record_video_fee(VIDEO_PRICE_VND)
            wait_download(jid, dest)
            return
        if status == "canceled":
            last_err = "canceled"
        else:
            last_err = code or status or "failed"
        if code in kling.NO_RETRY_JOB:
            store.state["status"] = "needs_edit"
            store.state["pause"] = {"kind": kind, "reason": PUBLIC_POLICY if code == "POLICY_VIOLATION_NO_REFUND" else PUBLIC_NEED_EDIT}
            store.public(PUBLIC_POLICY if code == "POLICY_VIOLATION_NO_REFUND" else PUBLIC_NEED_EDIT)
            store.save()
            raise kling.KlingError(422, code, last_err)
        if attempt >= MAX_RETRY:
            store.state["status"] = "needs_edit"
            store.state["pause"] = {"kind": kind, "reason": PUBLIC_NEED_EDIT}
            store.public(PUBLIC_NEED_EDIT)
            store.save()
            raise kling.KlingError(422, last_err, last_err)
        store.public(f"{kind}: gửi lại ({attempt + 1}/{MAX_RETRY})")


def execute(store: RunStore, cfg: dict, files: dict[str, list[Path]]) -> None:
    store.state["status"] = "running"
    store.state["config"] = {k: cfg[k] for k in cfg if k != "shots"}
    store.public("Bắt đầu lượt")
    store.save()
    if cfg.get("videoMode"):
        _execute_single_video(store, cfg, files)
        return
    wanted_base = _video_settings(cfg)
    shots = cfg.get("shots") or []
    n = max(1, min(10, int(cfg.get("shotCount") or len(shots) or 1)))
    shots = (shots + [{}] * n)[:n]
    prev_end: Path | None = None
    videos: list[Path] = []

    for i in range(n):
        shot = shots[i]
        shot_dir = store.dir / f"shot_{i + 1:02d}"
        shot_dir.mkdir(exist_ok=True)
        start_spec = shot.get("start") or {}
        end_spec = shot.get("end") or {}
        start_mode, start_paths = _start_for_shot(files, start_spec, i, prev_end)
        end_mode = end_spec.get("mode") or "keep"
        end_paths = _files_for(files, f"s{i + 1}_end") or files.get(f"shot{i + 1}_end") or []

        start_png = shot_dir / "start.png"
        end_png = shot_dir / "end.png"

        store.state["step"] = f"Shot {i + 1}: khung đầu"
        store.public(store.state["step"])
        _materialize_frame(store, start_mode, start_paths, start_spec.get("prompt") or "", start_png, f"shot{i + 1}-start")

        store.state["step"] = f"Shot {i + 1}: khung cuối"
        store.public(store.state["step"])
        _materialize_frame(store, end_mode, end_paths, end_spec.get("prompt") or "", end_png, f"shot{i + 1}-end")

        store.state["step"] = f"Shot {i + 1}: video"
        store.public(store.state["step"])
        mp4 = shot_dir / "video.mp4"
        wanted = dict(wanted_base)
        shot_model = (shot.get("model") or cfg.get("model") or wanted.get("model") or "2.6")
        wanted["model"] = str(shot_model).split(" — ")[0].strip()
        settings, use_tail = _pick_video_rule(wanted, True)
        start_key = kling.upload_path(start_png)
        end_key = kling.upload_path(end_png)
        prompt = (shot.get("videoPrompt") or shot.get("video_prompt") or "").strip()
        if not prompt:
            raise ValueError(f"Shot {i + 1}: thiếu prompt video")

        store.internal(
            f"video rule model={settings.get('model')} {settings.get('durationSeconds')}s "
            f"{settings.get('resolution')} tail={use_tail}"
        )
        if not use_tail:
            store.public("Video shot này dùng ảnh đầu (chưa có mức giá ảnh cuối).")

        def make_video():
            body = {
                "prompt": prompt,
                "imageKeys": [start_key],
                "settings": settings,
            }
            qbody = {
                "settings": settings,
                "imageCount": 1,
            }
            if use_tail:
                body["endFrameKey"] = end_key
                qbody["tailImage"] = True
            return body, qbody

        def dl_video(jid: int, dest: Path):
            url = kling.video_url(jid)
            kling.download(url, dest)

        _run_job_with_retry(store, f"video shot {i + 1}", make_video, dl_video, mp4)
        videos.append(mp4)
        prev_end = end_png
        store.state["files"][f"shot{i + 1}_start"] = str(start_png)
        store.state["files"][f"shot{i + 1}_end"] = str(end_png)
        store.state["files"][f"shot{i + 1}_video"] = str(mp4)
        store.save()

    if n > 1:
        full = store.dir / "full.mp4"
        store.public("Ghép phim")
        try:
            _ffmpeg_concat(videos, full)
            store.state["files"]["full"] = str(full)
        except FileNotFoundError:
            store.internal("ffmpeg missing")
            store.public("Ghép phim chưa chạy (thiếu ffmpeg trên máy chủ)")
        except subprocess.CalledProcessError as e:
            store.internal(f"ffmpeg: {e.stderr[:400] if e.stderr else e}")
            store.public("Ghép phim lỗi — từng shot vẫn tải được")
    store.state["status"] = "success"
    store.state["step"] = PUBLIC_OK
    store.public(PUBLIC_OK)
    store.save()


def _materialize_frame(
    store: RunStore,
    mode: str,
    paths: list[Path],
    prompt: str,
    dest: Path,
    label: str,
) -> None:
    if mode != "generate":
        if not paths:
            raise ValueError(f"{label}: cần 1 ảnh khi giữ nguyên")
        _copy_keep(paths[0], dest)
        store.public(f"{label}: giữ nguyên ảnh")
        return
    if not prompt.strip():
        raise ValueError(f"{label}: thiếu prompt chỉnh khung")
    keys = [kling.upload_path(p) for p in paths[:10]]
    settings = {"model": "kolors-4.0", "resolution": "2k", "durationSeconds": 0}

    def make_img():
        body: dict[str, Any] = {
            "jobType": "image_generation",
            "prompt": prompt.strip(),
            "settings": settings,
        }
        qbody: dict[str, Any] = {
            "jobType": "image_generation",
            "imageCount": 1,
            "prompt": prompt.strip(),
            "settings": settings,
        }
        if keys:
            body["imageKeys"] = keys
            qbody["imageKeys"] = keys
        return body, qbody

    def dl_img(jid: int, dest_path: Path):
        url = kling.image_url(jid)
        kling.download(url, dest_path)

    _run_job_with_retry(store, f"ảnh {label}", make_img, dl_img, dest)
    store.public(f"{label}: đã có khung")
