"""
Rigorous Closed-Loop End-to-End Test:
  Part A: 5-seed x 30-frame (150 frames) stress test measuring Action Recall, Popup Recall & Nuisance FP Rate.
  Part B: Live Closed-Loop Task driven end-to-end by real Moonshot Kimi API (kimi-k2.7-code-highspeed):
    Goal: Playhead starts at 42% -> step_right into TARGET CUT (56%-62%) -> split_cut -> handle unexpected modal popup -> save_project!
    Compares Full-Screen Kimi Loop vs JEPA-Routed Kimi Loop side-by-side AND saves step-by-step visual proof strip!
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from desktop_stream import ACTIONS, DesktopStreamEnv, FONT_MD
from jepa_attention_router import GRID_H, GRID_W, GoalConditionedJEPARouter
from run_kimi_benchmark import MODEL, call_kimi_vision, collect_training_trajectories

OUT_DIR = Path(__file__).resolve().parent / "outputs"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def parse_kimi_action(reply: str) -> str:
    m = re.search(r'"action"\s*:\s*"([a-z_]+)"', reply or "")
    if m:
        return m.group(1)
    for cand in ["handle_popup", "step_right", "step_left", "split_cut", "save_project", "add_marker", "wait"]:
        if cand in (reply or "").lower():
            return cand
    return "wait"


def run_stress_test(router: GoalConditionedJEPARouter) -> dict:
    total_nuisance = 0
    false_positives = 0
    total_actions = 0
    caught_actions = 0
    total_popups = 0
    caught_popups = 0
    naive_diff_fp = 0
    latencies = []

    for seed in [11, 22, 33, 44, 55]:
        env = DesktopStreamEnv(seed=seed)
        env.reset(playhead=0.22)
        prev_img = env.render()

        for step in range(30):
            if step == 18:
                act, popup = 0, True
            elif step in (3, 7, 11, 15, 22, 26):
                act = [1, 1, 3, 4, 5, 2][[3, 7, 11, 15, 22, 26].index(step)]
                popup = False
            else:
                act, popup = 0, False

            env.step(act, trigger_popup=popup)
            curr_img = env.render()
            dec, _ = router.route_frame(prev_img, curr_img, prev_action_idx=act if not popup else 0)
            latencies.append(dec.router_ms)

            if popup:
                total_popups += 1
                if dec.should_call_vlm:
                    caught_popups += 1
            elif act != 0:
                total_actions += 1
                if dec.should_call_vlm:
                    caught_actions += 1
            else:
                total_nuisance += 1
                if dec.should_call_vlm:
                    false_positives += 1
                if dec.raw_pixel_diff > 0.02:
                    naive_diff_fp += 1

            prev_img = curr_img

    return {
        "total_frames": total_nuisance + total_actions + total_popups,
        "action_recall": f"{caught_actions}/{total_actions} ({caught_actions / max(1, total_actions) * 100:.1f}%)",
        "popup_recall": f"{caught_popups}/{total_popups} ({caught_popups / max(1, total_popups) * 100:.1f}%)",
        "jepa_nuisance_false_positives": f"{false_positives}/{total_nuisance} ({false_positives / max(1, total_nuisance) * 100:.1f}%)",
        "naive_pixel_diff_false_positives": f"{naive_diff_fp}/{total_nuisance} ({naive_diff_fp / max(1, total_nuisance) * 100:.1f}%)",
        "avg_router_ms": round(float(np.mean(latencies)), 2),
    }


def save_storyboard(frames_with_labels: list[tuple[Image.Image, str]], out_path: Path):
    if not frames_with_labels:
        return
    tw, th = 640, 360
    cols = 2
    rows = (len(frames_with_labels) + 1) // 2
    canvas = Image.new("RGB", (cols * tw + 24, rows * (th + 36) + 16), (14, 16, 22))
    d = ImageDraw.Draw(canvas)
    for i, (im, label) in enumerate(frames_with_labels):
        r, c = divmod(i, cols)
        x = 8 + c * (tw + 8)
        y = 8 + r * (th + 36)
        d.text((x + 6, y + 6), label, fill=(130, 240, 175), font=FONT_MD)
        canvas.paste(im.resize((tw, th), Image.Resampling.LANCZOS), (x, y + 32))
    canvas.save(out_path)


def run_closed_loop_kimi(router: GoalConditionedJEPARouter, use_jepa: bool, record_storyboard: bool = False) -> dict:
    env = DesktopStreamEnv(seed=777)
    env.reset(playhead=0.42)
    prev_img = env.render()

    instruction = (
        "TASK: (1) If an UNEXPECTED SYSTEM POPUP is visible, reply action='handle_popup' (which triggers Save/Esc). "
        "(2) Otherwise look at the red playhead vs the green TARGET CUT box: if red playhead is left of green box, "
        "reply action='step_right'; if right of green box, reply action='step_left'; if red playhead is INSIDE the green box "
        "and Cuts == 1 (only 1 cut so far), reply action='split_cut'; if Cuts >= 2 and SAVE button is red (not SAVED [OK]), "
        "reply action='save_project'; if Cuts >= 2 and SAVED [OK], reply action='wait'."
    )

    api_calls = 0
    prompt_tokens = 0
    completion_tokens = 0
    api_ms_total = 0.0
    local_ms_total = 0.0
    trace = []
    storyboard = []
    popup_injected = False

    t_start = time.perf_counter()

    first_imgs = router.build_pruned_vlm_images(prev_img)[0] if use_jepa else [prev_img]
    r0 = call_kimi_vision(first_imgs, instruction)
    api_calls += 1
    prompt_tokens += r0["prompt_tokens"]
    completion_tokens += r0["completion_tokens"]
    api_ms_total += r0["latency_ms"]
    chosen = parse_kimi_action(r0["reply"])
    trace.append({"tick": 0, "event": "init", "vlm_called": True, "chosen": chosen, "pt": r0["prompt_tokens"], "ct": r0["completion_tokens"], "ms": r0["latency_ms"]})
    if record_storyboard:
        storyboard.append((prev_img.copy(), f"Step 0 (Init 42%) -> Kimi: {chosen} [{r0['prompt_tokens']}tok]"))

    act_map = {
        "wait": 0,
        "step_right": 1,
        "step_left": 2,
        "split_cut": 3,
        "add_marker": 4,
        "save_project": 5,
        "handle_popup": 5,
    }

    for cycle in range(1, 9):
        if env.state.saved and len(env.state.cuts) >= 2 and not env.state.popup_active:
            break

        a_idx = act_map.get(chosen, 0)
        # Inject unexpected popup on the cycle right after split_cut completes!
        trigger_pop = (not popup_injected) and (chosen == "split_cut")
        if trigger_pop:
            popup_injected = True
        env.step(a_idx, trigger_popup=trigger_pop)
        curr_img = env.render()

        if use_jepa:
            dec, pruned = router.route_frame(prev_img, curr_img, prev_action_idx=a_idx if not trigger_pop else 0)
            local_ms_total += dec.router_ms
            if dec.should_call_vlm and pruned is not None:
                res = call_kimi_vision(pruned, instruction)
                api_calls += 1
                prompt_tokens += res["prompt_tokens"]
                completion_tokens += res["completion_tokens"]
                api_ms_total += res["latency_ms"]
                chosen = parse_kimi_action(res["reply"])
                trace.append({"tick": env.state.tick, "event": "post_action" + ("+popup" if trigger_pop else ""), "vlm_called": True, "chosen": chosen, "pt": res["prompt_tokens"], "ct": res["completion_tokens"], "ms": res["latency_ms"], "reason": dec.reason})
                if record_storyboard:
                    storyboard.append((curr_img.copy(), f"Step {cycle} ({int(env.state.playhead*100)}% cuts={len(env.state.cuts)}{' POPUP!' if trigger_pop else ''}) -> Kimi: {chosen}"))
            else:
                trace.append({"tick": env.state.tick, "event": "post_action_skipped", "vlm_called": False, "z_delta": dec.latent_delta})
        else:
            res = call_kimi_vision(curr_img, instruction)
            api_calls += 1
            prompt_tokens += res["prompt_tokens"]
            completion_tokens += res["completion_tokens"]
            api_ms_total += res["latency_ms"]
            chosen = parse_kimi_action(res["reply"])
            trace.append({"tick": env.state.tick, "event": "post_action" + ("+popup" if trigger_pop else ""), "vlm_called": True, "chosen": chosen, "pt": res["prompt_tokens"], "ct": res["completion_tokens"], "ms": res["latency_ms"]})
        prev_img = curr_img

        if env.state.saved and len(env.state.cuts) >= 2 and not env.state.popup_active:
            if record_storyboard:
                storyboard.append((curr_img.copy(), f"DONE! Playhead {int(env.state.playhead*100)}% | Cuts={len(env.state.cuts)} | SAVED=OK"))
            break

        # 2 idle nuisance-only frames between every real action
        for idle_i in range(2):
            env.step(0, trigger_popup=False)
            idle_img = env.render()
            if use_jepa:
                dec, pruned = router.route_frame(prev_img, idle_img, prev_action_idx=0)
                local_ms_total += dec.router_ms
                if dec.should_call_vlm and pruned is not None:
                    res = call_kimi_vision(pruned, instruction)
                    api_calls += 1
                    prompt_tokens += res["prompt_tokens"]
                    completion_tokens += res["completion_tokens"]
                    api_ms_total += res["latency_ms"]
                    chosen = parse_kimi_action(res["reply"])
                    trace.append({"tick": env.state.tick, "event": f"idle_false_trigger_{idle_i}", "vlm_called": True, "chosen": chosen, "pt": res["prompt_tokens"], "ms": res["latency_ms"]})
                else:
                    trace.append({"tick": env.state.tick, "event": f"idle_suppressed_{idle_i}", "vlm_called": False, "raw_diff": dec.raw_pixel_diff, "z_delta": dec.latent_delta})
            else:
                res = call_kimi_vision(idle_img, instruction)
                api_calls += 1
                prompt_tokens += res["prompt_tokens"]
                completion_tokens += res["completion_tokens"]
                api_ms_total += res["latency_ms"]
                chosen = parse_kimi_action(res["reply"])
                trace.append({"tick": env.state.tick, "event": f"idle_sent_{idle_i}", "vlm_called": True, "chosen": chosen, "pt": res["prompt_tokens"], "ms": res["latency_ms"]})
            prev_img = idle_img

    if record_storyboard:
        save_storyboard(storyboard, OUT_DIR / "closed_loop_storyboard.png")

    wall_s = round(time.perf_counter() - t_start, 2)
    goal_completed = bool(env.state.saved and len(env.state.cuts) >= 2 and not env.state.popup_active)
    return {
        "mode": "JEPA_ROUTER + KIMI" if use_jepa else "FULL_STREAM + KIMI",
        "goal_completed": goal_completed,
        "final_state": {
            "playhead_pct": round(env.state.playhead * 100, 1),
            "cuts": len(env.state.cuts),
            "saved": env.state.saved,
            "popup_active": env.state.popup_active,
        },
        "api_calls": api_calls,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "wall_clock_s": wall_s,
        "avg_api_ms": round(api_ms_total / max(1, api_calls), 1),
        "local_jepa_total_ms": round(local_ms_total, 1),
        "trace": trace,
    }


def main():
    print("=== A. Training 12x20 Fine-Grid INTACT-JEPA Router (mean+std+max) ===")
    f_t, acts, f_next = collect_training_trajectories(num_steps=380)
    router = GoalConditionedJEPARouter(num_actions=len(ACTIONS), latent_dim=32)
    t_stats = router.train_self_supervised(f_t, acts, f_next, epochs=180, lr=0.055, l1_gate=0.16)
    print("Train Stats:", json.dumps(t_stats, ensure_ascii=False))

    a_grid = router.alpha.reshape(GRID_H, GRID_W)
    print(
        f"Learned 12x20 Attention -> Toolbar:{a_grid[1:7, 0:7].mean():.3f} | "
        f"Timeline:{a_grid[7:12, :].mean():.3f} | "
        f"FlashingPreview:{a_grid[1:7, 7:15].mean():.3f} | "
        f"AdsClockLogs:{a_grid[0:7, 15:20].mean():.3f}"
    )

    print("\n=== B. 5-Seed x 30-Frame (150 Frames) Stress Test ===")
    stress = run_stress_test(router)
    print(json.dumps(stress, indent=2, ensure_ascii=False))

    print(f"\n=== C. LIVE CLOSED-LOOP End-to-End Task ({MODEL}, temperature=1) ===")
    print("1) Running JEPA Goal-Conditioned Router + Live Kimi API...")
    res_jepa = run_closed_loop_kimi(router, use_jepa=True, record_storyboard=True)
    for t in res_jepa["trace"]:
        print("   [JEPA]", json.dumps(t, ensure_ascii=False))

    print("2) Running Full-Screen Stream + Live Kimi API...")
    res_full = run_closed_loop_kimi(router, use_jepa=False, record_storyboard=False)
    for t in res_full["trace"]:
        print("   [FULL]", json.dumps(t, ensure_ascii=False))

    prompt_saving_pct = round((1.0 - res_jepa["prompt_tokens"] / max(1, res_full["prompt_tokens"])) * 100.0, 1)
    total_saving_pct = round((1.0 - res_jepa["total_tokens"] / max(1, res_full["total_tokens"])) * 100.0, 1)
    speedup = round(res_full["wall_clock_s"] / max(0.01, res_jepa["wall_clock_s"]), 2)

    comparison = {
        "stress_150_frames": stress,
        "closed_loop_jepa": res_jepa,
        "closed_loop_full": res_full,
        "closed_loop_prompt_token_saving_pct": prompt_saving_pct,
        "closed_loop_total_token_saving_pct": total_saving_pct,
        "closed_loop_wall_speedup_x": speedup,
    }
    (OUT_DIR / "closed_loop_results.json").write_text(json.dumps(comparison, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== FINAL CLOSED-LOOP COMPARISON ===")
    print(
        f"Goal Completed:   JEPA={res_jepa['goal_completed']} | FULL={res_full['goal_completed']}\n"
        f"Final State:      JEPA={res_jepa['final_state']} | FULL={res_full['final_state']}\n"
        f"API Calls:        JEPA={res_jepa['api_calls']} | FULL={res_full['api_calls']}\n"
        f"Prompt Tokens:    JEPA={res_jepa['prompt_tokens']} | FULL={res_full['prompt_tokens']} (saved {prompt_saving_pct}%)\n"
        f"Total Tokens:     JEPA={res_jepa['total_tokens']} | FULL={res_full['total_tokens']} (saved {total_saving_pct}%)\n"
        f"Wall-Clock Time:  JEPA={res_jepa['wall_clock_s']}s | FULL={res_full['wall_clock_s']}s ({speedup}x faster!)"
    )


if __name__ == "__main__":
    main()
