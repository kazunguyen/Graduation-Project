"""Turn the JSON files of step3_evaluate.py into results/summary.md (tables with decimal commas).

Run (from the repository root):  python Complementarity/summarize.py [--results-dir DIR]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

DS = ("devign", "reveal")
MINUS = "−"


def num(x, d=4, sign=False):
    if x is None or x != x:
        return "n/a"
    s = f"{abs(x):.{d}f}".replace(".", ",")
    if x < 0 and float(f"{abs(x):.{d}f}") != 0:
        return MINUS + s
    return ("+" + s) if sign else s


def delta(d):
    lo, hi = d["ci95"]
    return f"{num(d['value'], 4, True)} [{num(lo, 4, True)}; {num(hi, 4, True)}]"


VERDICT = {"benefit": "có lợi ích ≥ δ", "no_meaningful_benefit": "loại trừ lợi ích ≥ δ", "harm": "bất lợi",
           "inconclusive": "chưa đủ bằng chứng"}
COST_NOTE = ("B2: thời gian thực (giây) mỗi prompt trong các lượt chạy benchmark (llama.cpp, Q4_K_M, GPU Kaggle), ghi trong records. "
             "Các dòng còn lại: CPU-giây của tiến trình trên máy này (mọi luồng). Vector CodeT5 đã được lưu nên chi phí tạo embedding "
             "không nằm trong bảng. SUP-METRIC và 34 cột SRC-34 cần thêm 26 chỉ số mã tĩnh (dòng cuối của mỗi dataset).")


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results-dir", type=Path, default=Path(__file__).resolve().parent / "results")
    r = ap.parse_args().results_dir
    load = lambda n: json.loads((r / f"{n}.json").read_text(encoding="utf-8"))
    anchors, pqve_b2, rh, routing, cost = (load(n) for n in ("anchors_vs_b2", "pqve_b2", "repair_harm", "routing", "cost"))
    out = ["# Kết quả (test split, mỗi mô hình ở ngưỡng riêng; Δ = M(A) − M(B), CI 95% bootstrap ghép cặp theo nhóm)", ""]

    # 1. anchors
    rows = []
    for ds in DS:
        a = anchors["results"][ds]["arms"]
        for arm in ("SUP-LR", "SUP-MLP", "SUP-METRIC"):
            s = a[arm]["seeds"]["42"]
            rows.append([ds, f"{arm} − B2 (seed 42)", num(s["A"]["AP"]), num(s["A"]["AUROC"]), num(s["A"]["MCC"]),
                         delta(s["delta"]["AP"]), delta(s["delta"]["AUROC"]), delta(s["delta"]["MCC"])])
    out += ["## 1. Mốc có giám sát so với B2", "",
            table(["Dataset", "So sánh", "AP", "AUROC", "MCC", "ΔAP [CI 95%]", "ΔAUROC [CI 95%]", "ΔMCC [CI 95%]"], rows), ""]
    mlp = []
    for ds in DS:
        seeds = anchors["results"][ds]["arms"]["SUP-MLP"]["seeds"]
        mlp.append([ds] + [delta(seeds[s]["delta"]["MCC"]) for s in ("42", "43", "44")])
    out += ["ΔMCC của SUP-MLP − B2 theo seed (SUP-LR và SUP-METRIC cho cùng điểm ở cả ba seed):", "",
            table(["Dataset", "seed 42", "seed 43", "seed 44"], mlp), ""]
    rows = []
    for ds in DS:
        h = anchors["results"][ds]["arms"]["H5.1"]
        rows.append([ds, num(h["delta_MCC"], 4, True), num(h["AUROC_SUP_LR"])] + ["đạt" if v else "không đạt" for v in h["criteria"].values()])
    out += ["H5.1 (ΔMCC(SUP-LR − B2) ≥ 0,15 với CI trên 0; AUROC(SUP-LR) ≥ 0,68):", "",
            table(["Dataset", "ΔMCC", "AUROC(SUP-LR)", "ΔMCC ≥ 0,15 và CI trên 0", "AUROC ≥ 0,68"], rows), ""]

    # 2. PQVE / PQVE-B2
    rows = []
    for ds in DS:
        p = pqve_b2["results"][ds]
        rows.append([ds, num(p["B"]["AP"]), num(p["B"]["AUROC"]), num(p["B"]["MCC"]), num(p["A"]["AP"]), num(p["A"]["AUROC"]), num(p["A"]["MCC"]),
                     delta(p["delta"]["AP"]), delta(p["delta"]["AUROC"]), delta(p["delta"]["MCC"]), VERDICT[p["verdict_MCC"]]])
    out += ["## 2. PQVE-B2 − PQVE", "",
            table(["Dataset", "PQVE AP", "AUROC", "MCC", "PQVE-B2 AP", "AUROC", "MCC", "ΔAP", "ΔAUROC", "ΔMCC", "Kết luận ΔMCC (δ = 0,02)"], rows), ""]
    h52 = [[ds, "đạt" if list(pqve_b2["results"][ds].values())[-1] else "không đạt",
            f"{num(pqve_b2['results'][ds]['sensitivity_shared_threshold']['tau'], 2)}", delta(pqve_b2["results"][ds]["sensitivity_shared_threshold"]["delta_MCC"])] for ds in DS]
    out += ["H5.2 (cận trên CI của ΔMCC < 0,02) và độ nhạy khi cả hai mô hình dùng chung ngưỡng của PQVE:", "",
            table(["Dataset", "H5.2", "Ngưỡng chung (của PQVE)", "ΔMCC ở ngưỡng chung [CI 95%]"], h52), ""]

    # 3. repair / harm
    out += ["## 3. Bảng sửa–hỏng (bộ phân loại → expert B2 ở ngưỡng khóa)", ""]
    rows = []
    for ds in DS:
        for name, b in rh["results"][ds].items():
            t, y0, y1 = b["repair_harm"]["total"], b["repair_harm"]["y=0"], b["repair_harm"]["y=1"]
            ref = b["reference_experts"]
            rnd = [v for k, v in ref.items() if k.startswith("RANDOM")][0]
            c = b["criterion_repair_le_random_q95"]
            rows.append([ds, name, f"{t['repair']} ({y0['repair']}/{y1['repair']})", f"{t['harm']} ({y0['harm']}/{y1['harm']})",
                         num(b["oracle_ceiling"], 4), f"{ref['ALL-0']['repair']}/{ref['ALL-0']['harm']}", f"{ref['ALL-1']['repair']}/{ref['ALL-1']['harm']}",
                         f"{num(rnd['repair']['mean'], 1)} (q95 {num(rnd['repair']['q95'], 1)})", f"{num(rnd['harm']['mean'], 1)}",
                         "đạt" if c["holds"] else "không đạt"])
    out += [table(["Dataset", "Bộ phân loại", "Sửa (y=0/y=1)", "Hỏng (y=0/y=1)", "Trần oracle", "ALL-0 sửa/hỏng", "ALL-1 sửa/hỏng",
                   "Expert ngẫu nhiên: sửa", "hỏng", "Sửa ≤ q95 ngẫu nhiên"], rows), ""]

    # 4. routing
    out += ["## 4. Routing theo ngân sách gọi LLM", ""]
    for ds in DS:
        for name in ("SUP-GATE", "SUP-LR", "PQVE"):
            rt = routing["results"][ds][name]
            rows = []
            for row in rt["rows"]:
                rows.append([row["policy"], f"{row['q']:.2f}".replace(".", ","), str(row["queries"]), num(row["mcc"]), num(row["balanced_accuracy"]), num(row["f1"]),
                             num(row["repair"], 0 if row["policy"] != "random" else 1), num(row["harm"], 0 if row["policy"] != "random" else 1)])
            out += [f"### {ds}, bộ phân loại {name} (ngưỡng {num(rt['gate_threshold'], 2)})", "",
                    table(["Policy", "q", "Số lượt gọi", "MCC", "BA", "F1", "Sửa", "Hỏng"], rows), ""]
            rows = [[f"{c['q']:.2f}".replace(".", ","), c["metric"], delta(c["benefit_minus_random"]), delta(c["benefit_minus_confidence"])] for c in rt["contrasts"]]
            out += [table(["q", "Chỉ số", "benefit − random [CI 95%]", "benefit − confidence [CI 95%]"], rows), ""]
    rows = []
    for ds in DS:
        h = routing["results"][ds]["H5.3"]
        ok = ["đạt" if v else "không đạt" for v in h["criteria"].values()]
        rows.append([ds, delta({"value": h["delta_BA_benefit_minus_random_at_10pct"], "ci95": h["ci95"]}), delta(h["delta_BA_benefit_minus_confidence"]),
                     delta(h["delta_MCC_benefit_minus_confidence"])] + ok + [f"{sum(v for v in h['criteria'].values())}/4"])
    out += ["H5.3 (bộ phân loại SUP-GATE, q = 10%; bốn tiêu chí đã đăng ký):", "",
            table(["Dataset", "ΔBA(benefit − random)", "ΔBA(benefit − confidence)", "ΔMCC(benefit − confidence)", "(1) BA vs confidence, cận trên < 0,02",
                   "(2) MCC vs confidence, cận trên < 0,02", "(3) BA vs random, cận trên < 0,01", "(4) sửa ≤ q95 ngẫu nhiên", "Đạt"], rows), ""]
    rows = []
    for ds in DS:
        for name, b in rh["results"][ds].items():
            s = b["sensitivity_expert_at_0_5"]
            rnd = s["random_expert_repair"]
            rows.append([ds, name, f"{num(100 * s['expert_positive_rate'], 1)}%", f"{s['repair_harm']['repair']} / {s['repair_harm']['harm']}",
                         f"{num(rnd['mean'], 1)} (q95 {num(rnd['q95'], 1)})", "đạt" if s["repair_harm"]["repair"] <= rnd["q95"] else "không đạt"])
    out += ["Độ nhạy: sửa–hỏng khi B2 được đọc ở ngưỡng 0,5 (như lần chạy Step 6 cũ) thay cho ngưỡng khóa:", "",
            table(["Dataset", "Bộ phân loại", "Tỷ lệ đoán 1 của B2", "Sửa / hỏng", "Expert ngẫu nhiên sửa", "Sửa ≤ q95"], rows), ""]

    # 5. cost
    out += ["## 5. Chi phí", "", COST_NOTE, ""]
    rows = []
    for ds in DS:
        b = cost["B2"]
        rows.append([ds, "B2 (GPU)", "—", num(b[f"{ds}/test"]["seconds_per_1000_samples"], 0)])
        for arm, v in cost["CPU"]["anchors"][ds].items():
            if isinstance(v, dict):
                rows.append([ds, arm.replace("|", " seed "), num(v["fit_cpu_seconds"], 1), num(v["predict_1000_cpu_seconds"], 4)])
        for m, v in cost["CPU"]["pqve_b2"][ds].items():
            rows.append([ds, m, num(v["fit_cpu_seconds"], 2), num(v["predict_1000_cpu_seconds"], 4)])
        rows.append([ds, "26 chỉ số mã tĩnh (1.000 hàm)", "—", num(cost["CPU"]["anchors"][ds]["static_metrics_1000_cpu_seconds"], 2)])
    out += [table(["Dataset", "Mô hình", "Huấn luyện (CPU-giây)", "Dự đoán 1.000 mẫu (giây; B2 là GPU-giây)"], rows), ""]
    (r / "summary.md").write_text("\n".join(out), encoding="utf-8")
    print(f"Wrote {r / 'summary.md'}")


if __name__ == "__main__":
    main()
