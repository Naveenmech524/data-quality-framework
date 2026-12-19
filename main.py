"""Run the quality framework and emit clean data, quarantine, and audit evidence."""
import argparse
import csv
import json
from pathlib import Path
from quality_engine import load_config, read_rows, evaluate


def run(input_file, reference_file, config_file, output_dir):
    config = load_config(config_file)
    rows = list(read_rows(input_file, config['columns']))
    reference = config['reference_field']
    ids = {r[reference] for r in read_rows(reference_file, [reference]) if r[reference]}
    accepted, rejected, report = evaluate(rows, config, ids)
    target = Path(output_dir)
    names = ('clean_orders.csv', 'rejected_orders.jsonl', 'quality_report.json')
    inputs = {Path(p).resolve() for p in (input_file, reference_file, config_file)}
    if any((target / name).resolve() in inputs for name in names):
        raise ValueError('Outputs must not overwrite input files')
    target.mkdir(parents=True, exist_ok=True)
    with (target / names[0]).open('w', newline='', encoding='utf-8') as sink:
        writer = csv.DictWriter(sink, fieldnames=config['columns'])
        writer.writeheader()
        writer.writerows(accepted)
    (target / names[1]).write_text(''.join(json.dumps(r) + '\n' for r in rejected), encoding='utf-8')
    (target / names[2]).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', default='data/orders.csv')
    parser.add_argument('--reference', default='data/customers.csv')
    parser.add_argument('--config', default='config/rules.json')
    parser.add_argument('--output', default='output')
    args = parser.parse_args()
    report = run(args.input, args.reference, args.config, args.output)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['quality_gate'] == 'PASS' else 2)
