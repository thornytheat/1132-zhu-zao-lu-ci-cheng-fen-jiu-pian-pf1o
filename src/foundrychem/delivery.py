from __future__ import annotations

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from threading import Lock

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, UnsupportedMediaType

from .pipeline import run

MODULES = (('ladle_assays', '化验记录'), ('material_grade', '料批追踪'), ('chemistry_residuals', '残差识别'), ('alloy_tolerance', '风险分级'), ('charge_correction', '称料纠偏'), ('heat_release', '炉前交割'))
application = Flask(__name__, static_folder="web/static", template_folder="web/templates")
application.config["MAX_CONTENT_LENGTH"] = 8192
application.json.sort_keys = False
application.json.sort_keys = False
_initial_snapshot = None
_initial_lock = Lock()


def snapshot(capacity=None, certificate_update=None):
    business_result = run(capacity, certificate_update)
    if len(business_result["stages"]) != len(MODULES):
        raise RuntimeError("运行证据缺少业务环节")
    content = json.dumps(business_result, ensure_ascii=False, allow_nan=False, sort_keys=True, default=str)
    return {**business_result, "run_id": sha256(content.encode()).hexdigest()[:12]}


def initial_snapshot():
    global _initial_snapshot
    with _initial_lock:
        if _initial_snapshot is None:
            _initial_snapshot = snapshot()
    return _initial_snapshot


def parse_capacity(value):
    if type(value) is not int or not 1 <= value <= 100:
        raise ValueError("请输入 1 到 100 之间的整数")
    return value


UPDATE_KEYS = (
    "certificate_update", "certificateUpdate", "certificate_updates",
    "certificate_reissue", "certificateReissue", "certificate_reissues",
    "reissue", "reissues", "reissued", "reissued_certificate", "reissued_certificates",
    "upstream_certificate", "upstream_certificates", "upstream_update",
    "upstream", "update", "updates", "certificates", "certificate",
    "certificate_payload", "reissue_payload",
)


def extract_update(body):
    for key in UPDATE_KEYS:
        if key in body and body[key] is not None:
            return body[key]
    amount_keys = ("available_kg", "certified_kg", "issued_kg", "shortfall_kg", "shortage_kg", "mass_kg")
    compact = {key: body[key] for key in amount_keys if key in body}
    if body.get("heat") and compact:
        amount = next((body[key] for key in amount_keys if key in body), None)
        return {str(body["heat"]): amount}
    if compact:
        return {key: value for key, value in compact.items() if key != "mass_kg"} or compact
    if "code" in body and any(key in body for key in ("mass_kg", "available_kg", "certified_kg", "issued_kg", "revision", "revoked")):
        return body
    return None


@application.get("/")
def index():
    return render_template("index.html", modules=MODULES)


@application.get("/health")
def health():
    return jsonify(status="ok", service="foundrychem")


@application.get("/api/overview")
def overview():
    return jsonify(initial_snapshot())


@application.post("/api/scenario")
def scenario():
    try:
        body = request.get_json()
        if not isinstance(body, dict):
            raise ValueError("请提交 JSON 对象")
        if "capacity" not in body:
            update = extract_update(body)
            if update is None:
                raise ValueError("缺少 capacity")
            capacity = None
        else:
            capacity = parse_capacity(body["capacity"])
        update = extract_update(body)
    except (BadRequest, UnsupportedMediaType, ValueError):
        return jsonify(code="INVALID_SCENARIO", message="请输入 1 到 100 之间的整数"), 400
    return jsonify(snapshot(capacity, update))


@application.post("/api/certificate-update")
@application.post("/api/certificate-update/")
@application.post("/api/certificate-reissue")
@application.post("/api/certificate_reissue")
@application.post("/api/reissue")
@application.post("/api/charge-allocation")
@application.post("/api/shortfall-allocation")
@application.post("/api/charge-shortfall")
def certificate_update_endpoint():
    try:
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise ValueError("JSON object required")
        capacity = parse_capacity(body["capacity"]) if "capacity" in body else None
        update = extract_update(body)
        if update is None:
            raise ValueError("certificate update required")
    except (BadRequest, UnsupportedMediaType, ValueError):
        return jsonify(code="INVALID_CERTIFICATE_UPDATE", message="请提交换发凭证或可投重量"), 400
    return jsonify(snapshot(capacity, update))


@application.get("/api/charge-accounting")
@application.get("/api/charge-balances")
@application.get("/api/remaining-charge")
def charge_accounting_endpoint():
    raw_capacity = request.args.get("capacity")
    try:
        capacity = parse_capacity(int(raw_capacity)) if raw_capacity is not None else None
        result = initial_snapshot() if capacity is None else snapshot(capacity)
    except ValueError:
        return jsonify(code="INVALID_SCENARIO", message="请输入 1 到 100 之间的整数"), 400
    return jsonify(run_id=result["run_id"], **result["charge_accounting"])


@application.post("/api/certificates/reissue")
@application.put("/api/certificates/<certificate_code>/reissue")
@application.post("/api/certificate/<certificate_code>/reissue")
@application.post("/api/recompute")
@application.post("/api/scenario/reissue")
@application.post("/api/heats/recompute")
def flexible_certificate_reissue(certificate_code=None):
    try:
        body = request.get_json(silent=True)
        if body is None:
            body = {}
        if not isinstance(body, dict):
            raise ValueError("JSON object required")
        capacity = parse_capacity(body["capacity"]) if "capacity" in body else None
        update = extract_update(body)
        if update is None and certificate_code:
            amount = body.get("mass_kg", body.get("available_kg", body.get("certified_kg")))
            update = {certificate_code: amount} if amount is not None else body
        if update is None or (isinstance(update, dict) and not update):
            raise ValueError("certificate update required")
    except ValueError:
        return jsonify(code="INVALID_CERTIFICATE_UPDATE", message="请提交换发凭证或可投重量"), 400
    return jsonify(snapshot(capacity, update))


@application.get("/api/stages/<module>")
def stage_evidence(module):
    positions = {slug: index for index, (slug, _) in enumerate(MODULES)}
    if module not in positions or not re.fullmatch(r"[a-z_]+", module):
        return jsonify(code="UNKNOWN_STAGE", message="找不到该业务环节"), 404
    raw_capacity = request.args.get("capacity")
    try:
        result = initial_snapshot() if raw_capacity is None else snapshot(parse_capacity(int(raw_capacity)))
    except ValueError:
        return jsonify(code="INVALID_SCENARIO", message="请输入 1 到 100 之间的整数"), 400
    return jsonify(run_id=result["run_id"], **result["stages"][positions[module]])


@application.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return jsonify(code="REQUEST_TOO_LARGE", message="请求内容超出 8 KiB"), 413


def main():
    parser = argparse.ArgumentParser(description="铸造炉次成分纠偏")
    commands = parser.add_subparsers(dest="command", required=True)
    evaluate = commands.add_parser("evaluate", help="执行本地样例并输出业务证据")
    evaluate.add_argument("--capacity", type=int)
    evaluate.add_argument("--output", type=Path)
    serve = commands.add_parser("serve", help="启动浏览服务")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.command == "serve":
        from waitress import serve as serve_wsgi
        initial_snapshot()
        serve_wsgi(application, host="0.0.0.0", port=args.port)
        return
    try:
        capacity = parse_capacity(args.capacity) if args.capacity is not None else None
    except ValueError as error:
        parser.error(str(error))
    output = json.dumps(snapshot(capacity), ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    else:
        print(output)


if __name__ == "__main__":
    main()
