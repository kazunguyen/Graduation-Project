import vertexai
from vertexai.generative_models import GenerativeModel
import json, csv, logging, math, os

vertexai.init(project="grace-enhanced", location="global")
model = GenerativeModel("publishers/qwen/models/qwen3-coder-480b-a35b-instruct-maas")

PROMPT_TEMPLATE = (
    "In the above code snippet, check for potential security vulnerabilities "
    "and output either 'Vulnerable' or 'Non-vulnerable'. "
    "You are now an excellent programmer."
    "You are conducting a function vulnerability detection task for C/C++ language."
)

PROCESSED_JSON = "./devign/processed/test_v2_processed.json"
RESULTS_CSV    = "./devign/results/v2_baseline.csv"
LOG_FILE       = "./devign/logs/v2_baseline.log"

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
fh = logging.FileHandler(LOG_FILE)
fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
logger.addHandler(fh)


def extract_prediction(text):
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


def load_existing_results():
    """Resume từ CSV nếu đã có kết quả trước đó."""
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
    preds, truths = load_existing_results()
    start_idx = len(preds)
    if start_idx > 0:
        print(f"♻️  Resuming from sample {start_idx}/{len(data)}")

    for i in range(start_idx, len(data)):
        row = data[i]
        prompt = row["func"][:4000] + PROMPT_TEMPLATE
        try:
            response = model.generate_content(prompt)
            raw = response.text.strip()
        except Exception as e:
            logger.error(f"Error sample {i}: {e}")
            raw = ""

        pred = extract_prediction(raw)
        preds.append(pred)
        truths.append(row["target"])

        # Save after every sample (checkpoint)
        with open(RESULTS_CSV, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Prediction", "Groundtruth"])
            w.writerows(zip(preds, truths))

        acc, prec, rec, f1 = metrics(preds, truths)
        mcc = calculate_mcc(preds, truths)
        msg = f"[{len(preds)}/{len(data)}] Acc:{acc:.4f} P:{prec:.4f} R:{rec:.4f} F1:{f1:.4f} MCC:{mcc:.4f}"
        print(msg)
        logger.info(msg)

if __name__ == "__main__":
    main()
