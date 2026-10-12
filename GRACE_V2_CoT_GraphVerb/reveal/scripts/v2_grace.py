import vertexai
from vertexai.generative_models import GenerativeModel, GenerationConfig
import json, csv, logging, math, os
from collections import Counter

vertexai.init(project="grace-enhanced", location="global")
model = GenerativeModel("publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas")

USE_SELF_CONSISTENCY = False
SC_NUM_SAMPLES = 3
SC_TEMPERATURE = 0.7

PROCESSED_JSON = "./reveal/processed/test_v2_processed.json"
RESULTS_CSV    = "./reveal/results/v2_grace.csv"
LOG_FILE       = "./reveal/logs/v2_grace.log"

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
fh = logging.FileHandler(LOG_FILE)
fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
logger.addHandler(fh)


def build_cot_prompt(code, graph_verbal, demos):
    """[C7] Chain-of-Thought prompt."""
    prompt = f"""[Function Under Analysis]
{code[:4000]}

[Security-Relevant Graph Analysis]
{graph_verbal[:2000]}

[Reference Examples]
"""
    for j, demo in enumerate(demos):
        demo_code = demo.get("code", "")[:1500]
        demo_label = demo.get("label", "Unknown")
        prompt += f"""Example {j+1} ({demo_label}):
{demo_code}

"""
    prompt += """[Analysis Instructions]
You are an expert C/C++ security researcher. Analyze the function above for vulnerabilities.
Think step by step:

Step 1 - Identify dangerous operations and external inputs:
List all potentially dangerous function calls (memcpy, malloc, free, strcpy, etc.),
pointer dereferences, and user-controlled data paths.

Step 2 - Trace data flow from sources to sinks:
Using the graph analysis above, trace how data flows from function parameters
or external inputs to dangerous operations. Note any missing bounds checks.

Step 3 - Check security properties:
For each dangerous operation, verify:
  a) Buffer bounds: Is the destination buffer large enough?
  b) Null checks: Are pointers validated before dereference?
  c) Integer safety: Can any size/index calculation overflow?
  d) Memory lifecycle: Is memory freed exactly once? No use-after-free?
  e) Error paths: Is memory properly freed on all error return paths?

Step 4 - Compare with reference examples:
Note key similarities and differences with the provided examples.

Step 5 - Final verdict:
Based on your analysis above, output your final answer as exactly
'Vulnerable' or 'Non-vulnerable' on the last line.
"""
    return prompt


def extract_prediction(text):
    lines = text.strip().split("\n")
    last_lines = " ".join(lines[-3:]).lower()
    if "non-vulnerable" in last_lines or "non vulnerable" in last_lines:
        return 0
    elif "vulnerable" in last_lines:
        return 1
    text_lower = text.strip().lower()
    if "non-vulnerable" in text_lower or "non vulnerable" in text_lower:
        return 0
    elif "vulnerable" in text_lower:
        return 1
    text_clean = text.strip().replace("`", "").strip()
    if text_clean == "0": return 0
    if text_clean == "1": return 1
    return 2


def calculate_mcc(preds, truths):
    tp = sum(1 for p, t in zip(preds, truths) if p == t == 1)
    tn = sum(1 for p, t in zip(preds, truths) if p == t == 0)
    fp = sum(1 for p, t in zip(preds, truths) if p == 1 and t == 0)
    fn = sum(1 for p, t in zip(preds, truths) if p == 0 and t == 1)
    denom = math.sqrt((tp+fp)*(tp+fn)*(tn+fp)*(tn+fn))
    return (tp*tn - fp*fn) / denom if denom else 0.0


def query_llm(prompt, temperature=0.0):
    try:
        config = GenerationConfig(temperature=temperature, max_output_tokens=1500)
        response = model.generate_content(prompt, generation_config=config)
        return response.text.strip()
    except Exception as e:
        logger.error(f"LLM Error: {e}")
        return ""


def predict_with_self_consistency(prompt, n_samples, temperature):
    """[C9] Self-Consistency: majority vote."""
    votes = []
    for _ in range(n_samples):
        raw = query_llm(prompt, temperature=temperature)
        pred = extract_prediction(raw)
        if pred in (0, 1):
            votes.append(pred)
    if not votes:
        return 2, ""
    counter = Counter(votes)
    majority = counter.most_common(1)[0][0]
    return majority, f"votes={dict(counter)}"


def load_existing_results():
    preds, truths = [], []
    if os.path.exists(RESULTS_CSV):
        with open(RESULTS_CSV, "r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                preds.append(int(row["Prediction"]))
                truths.append(int(row["Groundtruth"]))
    return preds, truths


def main():
    with open(PROCESSED_JSON, "r") as f:
        data = json.load(f)

    def metrics(preds, truths):
        tp = sum(1 for p, t in zip(preds, truths) if p == t == 1)
        tn = sum(1 for p, t in zip(preds, truths) if p == t == 0)
        fp = sum(1 for p, t in zip(preds, truths) if p == 1 and t == 0)
        fn = sum(1 for p, t in zip(preds, truths) if p == 0 and t == 1)
        n = len(preds)
        acc = (tp + tn) / n if n else 0
        prec = tp / (tp + fp) if (tp + fp) else 0
        rec = tp / (tp + fn) if (tp + fn) else 0
        f1 = 2*prec*rec / (prec+rec) if (prec+rec) else 0
        return acc, prec, rec, f1

    # Resume
    preds_list, truth_list = load_existing_results()
    start_idx = len(preds_list)
    if start_idx > 0:
        print(f"♻️  Resuming from sample {start_idx}/{len(data)}")

    for i in range(start_idx, len(data)):
        row = data[i]
        code = row["func"]
        graph_verbal = row.get("graph_verbal", "")
        demos = row.get("demonstrations", [])

        prompt = build_cot_prompt(code, graph_verbal, demos)

        if USE_SELF_CONSISTENCY:
            pred, detail = predict_with_self_consistency(prompt, SC_NUM_SAMPLES, SC_TEMPERATURE)
            print(f"SC: {detail} => {pred}")
        else:
            raw = query_llm(prompt, temperature=0.0)
            pred = extract_prediction(raw)
            print(f"Raw: {raw[:80]}... => {pred}")

        preds_list.append(pred)
        truth_list.append(row["target"])

        # Save after every sample (checkpoint)
        with open(RESULTS_CSV, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Prediction", "Groundtruth"])
            w.writerows(zip(preds_list, truth_list))

        acc, prec, rec, f1 = metrics(preds_list, truth_list)
        mcc = calculate_mcc(preds_list, truth_list)
        msg = f"[{len(preds_list)}/{len(data)}] Acc:{acc:.4f} P:{prec:.4f} R:{rec:.4f} F1:{f1:.4f} MCC:{mcc:.4f}"
        print(msg)
        logger.info(msg)


if __name__ == "__main__":
    main()
