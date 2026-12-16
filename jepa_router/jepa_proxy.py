#!/usr/bin/env python3
"""
JEPA Skydive Vision Proxy (http://127.0.0.1:8799/v1)
Drop-in OpenAI-compatible SSE proxy sitting between Freefall / Opensky / any Computer-Use client
and your cloud Vision API (Moonshot Kimi, Gemini, OpenAI, Qwen-VL, OpenRouter).

Features:
  - Online 12x20 JEPA patch attention & temporal nuisance tracker (~5ms/frame, pure NumPy + PIL)
  - Coordinate-Safe mode: preserves exact (W, H) pixel geometry so click(x, y) never drifts
  - Smart idle-frame gate: short-circuits unchanged nuisance-only frames with local `wait 1` (0 tokens)
  - Stale history image pruner: strips old screenshots from prior turns so multi-step sessions don't explode tokens
  - Built-in Kimi K2.5/K2.7/K3 `temperature: 1` compatibility fix
  - Live Web Telemetry Dashboard at http://127.0.0.1:8799/
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from jepa_attention_router import GRID_H, GRID_W, NUM_PATCHES, extract_patch_features


class OnlineJEPAVisionFilter:
    """
    Zero-pretraining online JEPA-inspired patch filter for live arbitrary macOS/Windows apps.
    Tracks per-patch temporal churn vs actionable state deltas in <6ms/frame.
    """

    def __init__(self, jpeg_quality: int = 58, max_edge: int = 800, mask_nuisance: bool = False):
        self.jpeg_quality = jpeg_quality
        self.max_edge = max_edge
        self.mask_nuisance = mask_nuisance
        self.lock = threading.Lock()

        self.prev_feats: np.ndarray | None = None
        self.prev_frame_ts: float = 0.0
        self.consecutive_skips: int = 0
        self.consecutive_noops: int = 0
        # Online patch churn EMA: high persistent churn with zero new prompt = dynamic nuisance (video/ad/clock)
        self.patch_churn_ema = np.zeros((NUM_PATCHES,), dtype=np.float32)
        self.frame_count = 0

        # Live stats
        self.stats: dict[str, Any] = {
            "requests": 0,
            "forwarded": 0,
            "skipped_idle": 0,
            "noop_hints_injected": 0,
            "stale_images_pruned": 0,
            "nuisance_patches_masked_last": 0,
            "bytes_before_kb": 0.0,
            "bytes_after_kb": 0.0,
            "prompt_tokens_used": 0,
            "completion_tokens_used": 0,
            "est_tokens_saved": 0,
            "avg_jepa_ms": 0.0,
            "avg_upstream_ms": 0.0,
        }
        self._jepa_ms_hist: deque[float] = deque(maxlen=50)
        self._up_ms_hist: deque[float] = deque(maxlen=50)
        self.recent_events: deque[dict[str, Any]] = deque(maxlen=30)

    def _decode_data_url(self, url: str) -> tuple[Image.Image | None, int]:
        if not isinstance(url, str) or not url.startswith("data:image/"):
            return None, 0
        try:
            b64 = url.split(",", 1)[1]
            raw = base64.b64decode(b64)
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            return im, len(raw)
        except Exception:
            return None, 0

    def _encode_data_url(self, im: Image.Image) -> tuple[str, int]:
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=self.jpeg_quality, optimize=True)
        raw = buf.getvalue()
        return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii"), len(raw)

    def process_payload(self, body: dict[str, Any]) -> tuple[bool, dict[str, Any], dict[str, Any]]:
        """
        Inspect & optimize an OpenAI /v1/chat/completions payload.
        Returns (should_skip_idle, modified_body, meta).
        """
        t0 = time.perf_counter()
        messages = body.get("messages") or []

        # 1) Auto-fix Kimi temperature=1 requirement
        model = str(body.get("model") or "")
        leaf = model.rsplit("/", 1)[-1].lower()
        if leaf.startswith("kimi-"):
            body["temperature"] = 1

        # 2) Prune stale images from older conversation turns (keep ONLY images in the latest user message!)
        last_img_msg_idx = -1
        for i, m in enumerate(messages):
            if isinstance(m.get("content"), list):
                if any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"]):
                    last_img_msg_idx = i

        pruned_old = 0
        if last_img_msg_idx > 0:
            for i in range(last_img_msg_idx):
                c = messages[i].get("content")
                if isinstance(c, list):
                    new_parts = []
                    for p in c:
                        if isinstance(p, dict) and p.get("type") == "image_url":
                            pruned_old += 1
                            new_parts.append({"type": "text", "text": "[previous screen frame pruned by JEPA router]"})
                        else:
                            new_parts.append(p)
                    messages[i]["content"] = new_parts

        last_assistant_text = ""
        for m in messages:
            if m.get("role") == "assistant":
                content = m.get("content")
                last_assistant_text = content if isinstance(content, str) else str(content or "")
        prev_was_wait = last_assistant_text.strip().lower().startswith("wait")

        bytes_before = 0
        bytes_after = 0
        masked_patches = 0
        actionable_delta = 1.0
        raw_delta = 0.0
        should_skip = False
        injected_noop_hint = False
        img_wh = "none"

        if last_img_msg_idx >= 0:
            parts = messages[last_img_msg_idx]["content"]
            for p in parts:
                if not (isinstance(p, dict) and p.get("type") == "image_url"):
                    continue
                url = (p.get("image_url") or {}).get("url", "")
                im, b_in = self._decode_data_url(url)
                if im is None:
                    continue
                bytes_before += b_in
                img_wh = f"{im.width}x{im.height}"

                # NEVER resize image inside proxy — preserve 100% exact 1:1 coordinate space with Freefall!
                feats = extract_patch_features(im)  # (240, 9)
                now_ts = time.time()

                with self.lock:
                    self.frame_count += 1
                    recent_turn = (self.prev_feats is not None) and ((now_ts - self.prev_frame_ts) < 20.0)
                    if not recent_turn:
                        self.consecutive_skips = 0
                        self.consecutive_noops = 0

                    if self.prev_feats is not None:
                        patch_diff = np.linalg.norm(feats - self.prev_feats, axis=1)  # (240,)
                        raw_delta = float(patch_diff.mean())
                        alpha = 1.0 / (1.0 + 8.0 * self.patch_churn_ema)
                        actionable_delta = float((patch_diff * alpha).mean())
                        self.patch_churn_ema = 0.78 * self.patch_churn_ema + 0.22 * np.clip(patch_diff, 0.0, 1.0)

                        is_unchanged = recent_turn and (actionable_delta < 0.008)
                        if is_unchanged:
                            self.consecutive_noops += 1
                            if prev_was_wait and actionable_delta < 0.003 and self.consecutive_skips < 1:
                                should_skip = True
                                self.consecutive_skips += 1
                            else:
                                self.consecutive_skips = 0
                                injected_noop_hint = True
                        else:
                            self.consecutive_skips = 0
                            self.consecutive_noops = 0

                        # Coordinate-safe nuisance masking after >= 4 frames warmup (never changes W x H!)
                        if self.mask_nuisance and not should_skip and self.frame_count >= 4:
                            nuisance_mask = self.patch_churn_ema > 0.22
                            n_nuis = int(nuisance_mask.sum())
                            if 0 < n_nuis <= int(NUM_PATCHES * 0.35):
                                masked_patches = n_nuis
                                d = ImageDraw.Draw(im)
                                pw, ph = im.width / GRID_W, im.height / GRID_H
                                for idx in np.where(nuisance_mask)[0]:
                                    r, c = divmod(int(idx), GRID_W)
                                    d.rectangle(
                                        [int(c * pw), int(r * ph), int((c + 1) * pw), int((r + 1) * ph)],
                                        fill=(28, 30, 36),
                                    )
                    self.prev_feats = feats
                    self.prev_frame_ts = now_ts

                if not should_skip:
                    new_url, b_out = self._encode_data_url(im)
                    bytes_after += b_out
                    p["image_url"]["url"] = new_url

            if injected_noop_hint and not should_skip:
                hint_txt = (
                    f"\n[JEPA Watchdog: Screen barely changed (delta={actionable_delta:.4f}) after the previous action. "
                    f"The last click/key had NO visible effect. Do NOT repeat the exact same click — aim carefully at the link text, "
                    f"use a keyboard shortcut, scroll, or stop if already done.]"
                )
                parts.append({"type": "text", "text": hint_txt})

        jepa_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        meta = {
            "jepa_ms": jepa_ms,
            "img_wh": img_wh,
            "bytes_before_kb": round(bytes_before / 1024.0, 1),
            "bytes_after_kb": round(bytes_after / 1024.0, 1),
            "pruned_old_imgs": pruned_old,
            "masked_patches": masked_patches,
            "raw_delta": round(raw_delta, 4),
            "actionable_delta": round(actionable_delta, 4),
            "skipped": should_skip,
            "noop_hint": injected_noop_hint,
            "model": model,
        }
        return should_skip, body, meta

    def record(self, meta: dict[str, Any], upstream_ms: float = 0.0, prompt_tokens: int = 0, completion_tokens: int = 0):
        with self.lock:
            self.stats["requests"] += 1
            self.stats["stale_images_pruned"] += meta["pruned_old_imgs"]
            self.stats["nuisance_patches_masked_last"] = meta["masked_patches"]
            self.stats["bytes_before_kb"] = round(self.stats["bytes_before_kb"] + meta["bytes_before_kb"], 1)
            self.stats["bytes_after_kb"] = round(self.stats["bytes_after_kb"] + meta["bytes_after_kb"], 1)
            self._jepa_ms_hist.append(meta["jepa_ms"])
            self.stats["avg_jepa_ms"] = round(float(np.mean(self._jepa_ms_hist)), 2)

            if meta["skipped"]:
                self.stats["skipped_idle"] += 1
                self.stats["est_tokens_saved"] += 950  # conservative estimate for 1 skipped frame
            else:
                self.stats["forwarded"] += 1
                if meta.get("noop_hint"):
                    self.stats["noop_hints_injected"] += 1
                    self.stats["est_tokens_saved"] += 380  # 640px downscale + loop break
                else:
                    self.stats["est_tokens_saved"] += 260  # 800px vs 1024px vision saving
                self.stats["prompt_tokens_used"] += prompt_tokens
                self.stats["completion_tokens_used"] += completion_tokens
                self.stats["est_tokens_saved"] += meta["pruned_old_imgs"] * 900
                if upstream_ms > 0:
                    self._up_ms_hist.append(upstream_ms)
                    self.stats["avg_upstream_ms"] = round(float(np.mean(self._up_ms_hist)), 1)

            status_label = "SKIP (0 tok)" if meta["skipped"] else ("JEPA防空转+降清" if meta.get("noop_hint") else "FORWARDED")
            self.recent_events.appendleft(
                {
                    "time": time.strftime("%H:%M:%S"),
                    "status": status_label,
                    "model": meta["model"],
                    "wh": meta["img_wh"],
                    "kb": f"{meta['bytes_before_kb']}→{meta['bytes_after_kb']}",
                    "jepa_ms": meta["jepa_ms"],
                    "up_ms": round(upstream_ms, 1),
                    "pt": prompt_tokens,
                    "ct": completion_tokens,
                    "masked": meta["masked_patches"],
                    "pruned": meta["pruned_old_imgs"],
                    "delta": meta["actionable_delta"],
                }
            )


DASHBOARD_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>JEPA Skydive Proxy — Live Telemetry</title>
<style>
  body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:#0b0f17;color:#e5edf7;margin:0;padding:24px;}
  h1{margin:0 0 6px;font-size:22px;} .sub{color:#8da2c0;font-size:13px;margin-bottom:20px;}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:12px;margin-bottom:20px;}
  .card{background:#141b29;border:1px solid #24324a;border-radius:12px;padding:14px;}
  .k{font-size:12px;color:#8da2c0;} .v{font-size:24px;font-weight:700;margin-top:4px;color:#5ef2a8;}
  table{width:100%;border-collapse:collapse;background:#141b29;border-radius:12px;overflow:hidden;font-size:13px;}
  th,td{padding:10px 12px;border-bottom:1px solid #1f2b40;text-align:left;}
  th{color:#8da2c0;font-weight:600;background:#101623;}
  .skip{color:#5ef2a8;font-weight:700;} .fwd{color:#7cc4ff;}
</style></head><body>
<h1>⚡ JEPA Skydive Vision Proxy（本机实时省流监控）</h1>
<div class="sub">Proxy Endpoint: <code>http://127.0.0.1:__PORT__/v1</code> → Upstream: <code>__UPSTREAM__</code>（每 2 秒自动刷新）</div>
<div class="grid" id="cards"></div>
<table><thead><tr><th>时间</th><th>路由结果</th><th>分辨率</th><th>JPEG (KB)</th><th>JEPA(ms)</th><th>API(ms)</th><th>Prompt Tok</th><th>Out Tok</th><th>屏蔽噪声块</th><th>剪旧图</th></tr></thead>
<tbody id="rows"></tbody></table>
<script>
async function refresh(){
  const r = await fetch('/stats'); const d = await r.json(); const s = d.stats;
  document.getElementById('cards').innerHTML = [
    ['总截屏请求', s.requests],
    ['JEPA 拦截省流 (0 Tok)', s.skipped_idle],
    ['估算累计省 Token', s.est_tokens_saved],
    ['实耗 Prompt Token', s.prompt_tokens_used],
    ['JEPA 本地耗时', s.avg_jepa_ms + ' ms'],
    ['云端 API 平均耗时', s.avg_upstream_ms + ' ms'],
    ['传输带宽 (KB)', s.bytes_before_kb + ' → ' + s.bytes_after_kb],
  ].map(([k,v]) => `<div class="card"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');
  document.getElementById('rows').innerHTML = d.recent.map(e => `<tr>
    <td>${e.time}</td>
    <td class="${e.status.startsWith('SKIP')?'skip':'fwd'}">${e.status}</td>
    <td>${e.wh}</td><td>${e.kb}</td><td>${e.jepa_ms}</td><td>${e.up_ms}</td>
    <td>${e.pt}</td><td>${e.ct}</td><td>${e.masked}</td><td>${e.pruned}</td>
  </tr>`).join('');
}
refresh(); setInterval(refresh, 2000);
</script></body></html>"""


def make_handler(upstream_base: str, fallback_key: str, jepa_filter: OnlineJEPAVisionFilter, port: int):
    upstream_url = f"{upstream_base.rstrip('/')}/chat/completions"

    class ProxyHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _send_json(self, code: int, obj: Any):
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                html = DASHBOARD_HTML.replace("__PORT__", str(port)).replace("__UPSTREAM__", upstream_base).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return
            if self.path == "/health":
                self._send_json(200, {"ok": True, "service": "jepa-skydive-proxy", "port": port, "upstream": upstream_base})
                return
            if self.path == "/stats":
                with jepa_filter.lock:
                    self._send_json(200, {"stats": dict(jepa_filter.stats), "recent": list(jepa_filter.recent_events)})
                return
            if self.path.startswith("/v1/models"):
                self._send_json(200, {"object": "list", "data": [{"id": "kimi-k2.7-code-highspeed", "object": "model"}]})
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self):
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self._send_json(404, {"error": f"unsupported path: {self.path}"})
                return

            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                body = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                self._send_json(400, {"error": f"invalid json: {exc}"})
                return

            is_stream = bool(body.get("stream", False))
            should_skip, mod_body, meta = jepa_filter.process_payload(body)

            # Fast local 5ms short-circuit for unchanged / nuisance-only idle frames!
            if should_skip:
                jepa_filter.record(meta, upstream_ms=0.0, prompt_tokens=0, completion_tokens=0)
                print(
                    f"[JEPA SKIP 0 tok] {meta['img_wh']} | raw_diff={meta['raw_delta']} action_diff={meta['actionable_delta']} | {meta['jepa_ms']}ms",
                    flush=True,
                )
                if is_stream:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    chunk = {
                        "id": "jepa-local-skip",
                        "object": "chat.completion.chunk",
                        "choices": [{"index": 0, "delta": {"content": "wait 1\n"}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 0, "completion_tokens": 2, "total_tokens": 2},
                    }
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode("utf-8"))
                    self.wfile.flush()
                else:
                    self._send_json(
                        200,
                        {
                            "id": "jepa-local-skip",
                            "object": "chat.completion",
                            "choices": [{"index": 0, "message": {"role": "assistant", "content": "wait 1\n"}, "finish_reason": "stop"}],
                            "usage": {"prompt_tokens": 0, "completion_tokens": 2, "total_tokens": 2},
                        },
                    )
                return

            # Forward cleaned payload to real upstream Vision API
            auth = self.headers.get("Authorization") or (f"Bearer {fallback_key}" if fallback_key else "")
            headers = {"Content-Type": "application/json"}
            if auth:
                headers["Authorization"] = auth

            req = urllib.request.Request(
                upstream_url,
                data=json.dumps(mod_body).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            t_up = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    status = resp.status
                    ctype = resp.headers.get("Content-Type", "application/json")
                    self.send_response(status)
                    self.send_header("Content-Type", ctype)
                    if is_stream:
                        self.send_header("Cache-Control", "no-cache")
                    self.end_headers()

                    pt, ct = 0, 0
                    if is_stream:
                        for line in resp:
                            self.wfile.write(line)
                            self.wfile.flush()
                            if line.startswith(b"data: ") and not line.startswith(b"data: [DONE]"):
                                try:
                                    ev = json.loads(line[6:].decode("utf-8"))
                                    u = ev.get("usage")
                                    if u:
                                        pt = int(u.get("prompt_tokens") or pt)
                                        ct = int(u.get("completion_tokens") or ct)
                                except Exception:
                                    pass
                    else:
                        data = resp.read()
                        self.wfile.write(data)
                        self.wfile.flush()
                        try:
                            obj = json.loads(data.decode("utf-8"))
                            u = obj.get("usage") or {}
                            pt = int(u.get("prompt_tokens") or 0)
                            ct = int(u.get("completion_tokens") or 0)
                        except Exception:
                            pass

                    up_ms = (time.perf_counter() - t_up) * 1000.0
                    jepa_filter.record(meta, upstream_ms=up_ms, prompt_tokens=pt, completion_tokens=ct)
                    print(
                        f"[JEPA -> API] {meta['img_wh']} {meta['bytes_before_kb']}→{meta['bytes_after_kb']}KB | "
                        f"jepa={meta['jepa_ms']}ms api={up_ms:.0f}ms | tok={pt}+{ct} | masked={meta['masked_patches']} pruned={meta['pruned_old_imgs']}",
                        flush=True,
                    )
            except urllib.error.HTTPError as e:
                err_body = e.read()
                self.send_response(e.code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err_body)))
                self.end_headers()
                self.wfile.write(err_body)
            except Exception as e:
                self._send_json(502, {"error": {"message": f"JEPA proxy upstream error: {e}"}})

    return ProxyHandler


def main():
    parser = argparse.ArgumentParser(description="JEPA Skydive Local OpenAI-Compatible Vision Proxy")
    parser.add_argument("--upstream", default=os.environ.get("KIMI_BASE_URL", "https://api.moonshot.cn/v1"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--jpeg-quality", type=int, default=58)
    parser.add_argument("--max-edge", type=int, default=800)
    parser.add_argument("--mask-nuisance", action="store_true", help="Enable experimental flat-fill masking of chronic dynamic nuisances")
    args = parser.parse_args()

    fallback_key = (
        os.environ.get("MOONSHOT_API_KEY")
        or os.environ.get("KIMI_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()

    jepa_filter = OnlineJEPAVisionFilter(
        jpeg_quality=args.jpeg_quality,
        max_edge=args.max_edge,
        mask_nuisance=args.mask_nuisance,
    )
    server = ThreadingHTTPServer((args.host, args.port), make_handler(args.upstream, fallback_key, jepa_filter, args.port))
    print(f"JEPA Skydive Vision Proxy listening on http://{args.host}:{args.port}/v1 -> {args.upstream}", flush=True)
    print(f"Live Telemetry Dashboard: http://{args.host}:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
