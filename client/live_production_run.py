"""Chạy thật 12 giai đoạn YouTube Production qua ClientBridge + server thật.

Không mock API: dùng Gemini, Kling (ảnh/video) và ElevenLabs thật đã cấu hình
trong server/.env. Có thể tiếp tục (resume) một project đã chạy dở:

    python live_production_run.py --folder <đường dẫn project>
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

from studio import production
from studio import production_stages as S
from studio import settings as Settings
from studio.web_bridge import ClientBridge

REFERENCE_SOURCE = Path(
    r"C:\Users\heise\Documents\StudioChuoiShot\projects\3-3680eabd\shot1_start.png"
)
TOPIC = "Vì sao bầu trời đổi màu tím cam lúc hoàng hôn"
DURATION = "3 phút"
DOCS = ("characters", "environments", "visual_style")


def log(message: str) -> None:
    print(f"[LIVE] {message}", flush=True)


def _argument(name: str) -> str:
    argv = sys.argv[1:]
    if name in argv and argv.index(name) + 1 < len(argv):
        return argv[argv.index(name) + 1]
    return ""


def _analysis_result() -> dict:
    return {
        "summary": "Một khung hình tối giản: nền tối, chủ thể trung tâm rõ ràng.",
        "character": {
            "observable": ["Chủ thể ở trung tâm khung hình."],
            "inferred": [],
            "recommendations": ["Giữ bố cục trung tâm khi tái tạo."],
        },
        "environment": {
            "observable": ["Nền tối, ít chi tiết."],
            "inferred": [],
            "recommendations": [],
        },
        "visual_style": {
            "observable": ["Phong cách cinematic, độ tương phản cao."],
            "inferred": [],
            "recommendations": [],
        },
        "narrative_illustration": {
            "observable": [], "inferred": [], "recommendations": [],
        },
    }


def main() -> int:
    settings = Settings.load()
    log(f"server={settings['serverUrl']} key={'có' if settings['clientKey'] else 'thiếu'}")
    bridge = ClientBridge(media_server=type("M", (), {"url_for": lambda s, p: ""})())
    factory = bridge._factory()
    log(f"health={factory.health()}")
    catalog = factory.catalog()
    log(f"video models={catalog.get('models')}")
    voices: list[dict] = []
    try:
        voices = factory.list_voices().get("voices") or []
        log(f"voices={[(v.get('voice_id'), v.get('name')) for v in voices[:5]]}")
    except Exception as exc:  # key thiếu quyền voices_read
        log(f"KHÔNG liệt kê được giọng ElevenLabs: {exc}")
        preset = os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
        if preset:
            voices = [{"voice_id": preset, "name": "preset"}]

    folder = _argument("--folder")
    if folder:
        log(f"TIẾP TỤC project={folder}")
    else:
        snapshot = bridge.create_project("Live 3 phút hoàng hôn", "youtube_production", 0)
        folder = snapshot["currentProject"]["folder"]
        log(f"project={folder}")
    path = Path(folder)

    def state() -> dict:
        return production.load(path)

    # 1. Setup
    if state()["stage_status"].get("setup") != "approved":
        bridge.save_production_inputs(folder, dict(
            state()["inputs"],
            topic=TOPIC,
            language="Vietnamese",
            target_duration=DURATION,
            target_audience="Người xem phổ thông",
            storytelling_style="documentary",
            tone="gần gũi, hấp dẫn",
            additional_requirements=(
                "Video YouTube 3 phút, có mở đầu thu hút và kết thúc rõ ràng."
            ),
        ))
        bridge.approve_production_stage(folder, "setup")
        log("1 setup approved")

    # 2. Concept
    if state()["stage_status"].get("concept") != "approved":
        current = state()
        if not current.get("selected_concept"):
            if current["concept_runs"] and current["concept_runs"][0]["concepts"]:
                concept = current["concept_runs"][0]["concepts"][0]
            else:
                current = bridge.generate_production_concepts(folder)
                concept = current["concept_runs"][0]["concepts"][0]
            log(f"2 concept: {concept['title']}")
            bridge.select_production_concept(folder, concept["id"])
        log("2 concept approved")

    # 3. Script
    if state()["stage_status"].get("script") != "approved":
        if not state().get("script_sections"):
            current = bridge.generate_production_script(folder)
            log(f"3 script sections={len(current['script_sections'])} "
                f"target={current['script'].get('target_duration')}")
        bridge.submit_production_script_for_approval(folder)
        bridge.approve_production_script(folder)
        log("3 script approved")

    # 4. Reference Analysis thủ công
    if state()["stage_status"].get("reference_analysis") != "approved":
        reference_dir = path / "assets" / "references"
        reference_dir.mkdir(parents=True, exist_ok=True)
        destination = reference_dir / REFERENCE_SOURCE.name
        if not destination.exists():
            destination.write_bytes(REFERENCE_SOURCE.read_bytes())
        bridge.save_production_inputs(folder, dict(
            state()["inputs"],
            reference_images=[{
                "id": "reference_1",
                "name": destination.name,
                "path": destination.relative_to(path).as_posix(),
            }],
        ))
        built = bridge.build_manual_reference_prompt(folder)
        (path / "manual_reference_prompt.txt").write_text(
            built["prompt"], encoding="utf-8",
        )
        log(f"4 master prompt saved ({len(built['prompt'])} ký tự)")
        payload = json.dumps({
            "analyses": [{"reference_id": "reference_1", "analysis": _analysis_result()}],
        }, ensure_ascii=False)
        bridge.import_manual_reference_analysis(folder, payload)
        log("4 reference approved")

    # 5. Visual Bible
    if state()["stage_status"].get("visual_bible") != "approved":
        for document_id in DOCS:
            current = state()
            if current["m3"]["bibles"][document_id]["status"] == "approved":
                continue
            if not current["m3"]["bibles"][document_id]["versions"]:
                current = bridge.generate_production_bible(folder, document_id)
                log(f"5 bible {document_id} generated")
            if document_id in {"characters", "environments"}:
                document = state()["m3"]["bibles"][document_id]
                version = next(
                    v for v in document["versions"]
                    if v["id"] == document["current_version_id"]
                )
                if any(not item.get("approved") for item in version["content"]["items"]):
                    bridge.save_production_bible(folder, document_id, {
                        **version["content"],
                        "items": [
                            {**item, "approved": True}
                            for item in version["content"]["items"]
                        ],
                    }, "Duyệt từng mục")
        bridge.submit_production_bibles_for_approval(folder)
        for document_id in DOCS:
            if state()["m3"]["bibles"][document_id]["status"] != "approved":
                bridge.approve_production_bible(folder, document_id)
        log("5 Visual Bible approved")

    # 6. Scene & shot planning
    if state()["stage_status"].get("scene_shot_planning") != "approved":
        if not state()["m4"].get("scenes"):
            bridge.generate_production_shot_plan(folder)
        bridge.approve_production_stage(folder, "scene_shot_planning")
    shots = S.all_shots(state())
    log(f"6 shot plan: {len(shots)} shot(s), đầu tiên={shots[0]['title']!r}")

    def recover_stale() -> None:
        current = production._require_state(path)
        changed = False
        for stage in ("m5", "m7"):
            for block in (current[stage].get("shots") or {}).values():
                if block.get("status") in {"processing", "running"}:
                    block["status"] = "failed"
                    block["error"] = "Lượt chạy trước bị ngắt"
                    changed = True
        if changed:
            production._write(path, current)
            log("Đã đánh dấu các shot bị ngắt là failed để chạy lại.")

    # 7. Storyboard (ảnh Kling thật cho tất cả shot)
    if state()["stage_status"].get("storyboard") != "approved":
        for index, item in enumerate(shots, 1):
            block = state()["m5"]["shots"].get(item["id"]) or {}
            if not block.get("versions"):
                bridge.generate_storyboard_image(folder, item["id"])
                log(f"7 storyboard {index}/{len(shots)}: {item['title']!r}")
        bridge.approve_production_stage(folder, "storyboard")
        log("7 storyboard approved")

    # 8. Asset preparation
    if state()["stage_status"].get("asset_preparation") != "approved":
        for item in shots:
            asset = (state()["m6"]["shots"].get(item["id"]) or {})
            if asset.get("status") == "ready":
                continue
            storyboard = state()["m5"]["shots"][item["id"]]
            version = next(
                v for v in storyboard["versions"]
                if v["id"] == storyboard["current_version_id"]
            )
            bridge.update_production_asset(folder, item["id"], {
                "start_frame": {"source": "storyboard", "path": version["path"]},
                "final_prompt": item.get("video_prompt")
                or "Cinematic sunset over the horizon.",
                "duration_seconds": 10,
            })
        bridge.approve_production_stage(folder, "asset_preparation")
        log("8 asset approved")

    # 9. Video generation (Kling video thật)
    if state()["stage_status"].get("video_generation") != "approved":
        pending = [
            item["id"] for item in shots
            if (state()["m7"]["shots"].get(item["id"]) or {}).get("status") != "success"
        ]
        if pending:
            bridge.set_video_generation_settings(folder, concurrency=3)
            log(f"9 tạo {len(pending)} video...")
            bridge.generate_production_videos(folder, pending)
        for item in shots:
            video = state()["m7"]["shots"].get(item["id"]) or {}
            log(f"9 video {item['title']!r} -> {video.get('status')}")
        bridge.approve_production_stage(folder, "video_generation")
        log("9 video approved")

    # 10. Voice & Audio
    if state()["stage_status"].get("voice_audio") != "approved":
        if voices:
            bridge.save_voice_settings(folder, {"voice_id": voices[0]["voice_id"]})
            current = state()
            if not current["m8"]["segments"]:
                current = bridge.prepare_voice_segments(folder)
            for segment in list(current["m8"]["segments"]):
                if segment.get("current_version_id"):
                    continue
                bridge.generate_voice_segment(folder, segment["id"])
                block = next(
                    s for s in state()["m8"]["segments"] if s["id"] == segment["id"]
                )
                log(f"10 voice {segment.get('section_title')!r} -> {block['status']}")
            bridge.approve_production_stage(folder, "voice_audio")
            log("10 voice approved")
        else:
            log("10 BỎ QUA voice: key ElevenLabs không có quyền voices_read và "
                "chưa đặt ELEVENLABS_VOICE_ID.")

    # 11. Subtitle & Timeline
    if state()["stage_status"].get("subtitle_timeline") != "approved":
        if not state()["m9"]["timeline"].get("tracks"):
            bridge.build_production_timeline(folder)
        if not state()["m9"].get("subtitles"):
            bridge.generate_production_subtitles(folder)
        log(f"11 timeline duration="
            f"{state()['m9']['timeline']['duration_seconds']}s "
            f"subtitles={len(state()['m9']['subtitles'])}")
        bridge.approve_production_stage(folder, "subtitle_timeline")
        log("11 timeline approved")

    # 12. Export
    if state()["stage_status"].get("export") != "approved":
        if not state()["m10"].get("last_export"):
            bridge.export_production_bundle(folder, "final")
        destination = state()["m10"]["last_export"]["destination"]
        check = bridge.verify_production_export(folder, destination)
        log(f"12 export={destination} verify={check['ok']}")
        bridge.approve_production_stage(folder, "export")
        log("12 export approved")
    log(f"HOÀN TẤT: {folder}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
