"""Open the generated HTML report or display forecast metrics in the terminal."""

import argparse
import csv
from pathlib import Path
import webbrowser

REPORTS = Path(__file__).resolve().parent / "reports"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal", action="store_true", help="Print the forecast metrics table.")
    args = parser.parse_args()

    if args.terminal:
        path = REPORTS / "forecast_metrics.csv"
        if not path.is_file():
            parser.exit(1, "Missing reports/forecast_metrics.csv. Run pipeline.py first.\n")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        model_width = max([len("Model"), *(len(row["model"]) for row in rows)])
        print(f"{'Model':<{model_width}}  {'Forecasts':>9}  {'MAE (14d)':>10}  {'Bias (14d)':>10}")
        for row in rows:
            print(f"{row['model']:<{model_width}}  {int(row['scored_forecasts']):>9}  "
                  f"{float(row['mae_14d']):>10.3f}  {float(row['bias_14d']):>10.3f}")
        return

    path = REPORTS / "inventory_report.html"
    if not path.is_file():
        parser.exit(1, "Missing reports/inventory_report.html. Run pipeline.py first.\n")
    if not webbrowser.open(path.as_uri()):
        parser.exit(1, f"Could not launch the browser. Open this URL: {path.as_uri()}\n")


if __name__ == "__main__":
    main()
