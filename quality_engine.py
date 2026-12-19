"""Config-driven, deterministic data-quality checks for a small CSV batch."""
import csv
import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


def load_config(path):
    rules = json.loads(Path(path).read_text(encoding='utf-8'))
    columns = rules['columns']
    if not columns or len(set(columns)) != len(columns):
        raise ValueError('Columns must be nonempty and unique')
    fields = (set(rules['required']) | set(rules['id_patterns'])
              | set(rules['integer_ranges']) | set(rules['decimal_ranges'])
              | set(rules['allowed_values']) | {rules['unique_key'], rules['date_field'], rules['reference_field']})
    if not fields <= set(columns):
        raise ValueError('Unknown rule field')
    for pattern in rules['id_patterns'].values():
        re.compile(pattern)
    for bounds in rules['integer_ranges'].values():
        lower, upper = bounds
        if type(lower) is not int or type(upper) is not int or lower > upper:
            raise ValueError('Invalid integer range')
    for bounds in rules['decimal_ranges'].values():
        lower, upper = map(Decimal, bounds)
        if not lower.is_finite() or not upper.is_finite() or lower > upper:
            raise ValueError('Invalid decimal range')
    threshold = rules['minimum_pass_rate_percent']
    if type(threshold) is not int or not 0 <= threshold <= 100:
        raise ValueError('Pass rate must be an integer from 0 to 100')
    if type(rules['max_age_days']) is not int or rules['max_age_days'] < 0:
        raise ValueError('max_age_days must be a nonnegative integer')
    parse_date(rules['as_of_date'])
    return rules


def parse_date(value):
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        raise ValueError('Expected YYYY-MM-DD')
    return date.fromisoformat(value)


def read_rows(path, columns):
    with Path(path).open(encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source, strict=True)
        if reader.fieldnames != columns:
            raise ValueError(f'Invalid CSV header in {Path(path).name}')
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f'Incorrect CSV field count near line {reader.line_num}')
            yield {k: v.strip() for k, v in row.items()}


def validate_row(row, rules, ids, duplicates):
    errors = []
    def fail(rule, field, dimension):
        errors.append({'rule': rule, 'field': field, 'dimension': dimension})
    for field in rules['required']:
        if not row[field]:
            fail('required', field, 'completeness')
    for field, pattern in rules['id_patterns'].items():
        if row[field] and not re.fullmatch(pattern, row[field]):
            fail('id_format', field, 'validity')
    for field, (lower, upper) in rules['integer_ranges'].items():
        if row[field]:
            if not re.fullmatch(r'[0-9]{1,9}', row[field]) or not lower <= int(row[field]) <= upper:
                fail('integer_range', field, 'validity')
    for field, (lower, upper) in rules['decimal_ranges'].items():
        value = row[field]
        if value:
            try:
                if not re.fullmatch(r'[0-9]{1,12}(\.[0-9]{1,2})?', value) or not Decimal(lower) <= Decimal(value) <= Decimal(upper):
                    fail('decimal_range', field, 'validity')
            except InvalidOperation:
                fail('decimal_range', field, 'validity')
    for field, allowed in rules['allowed_values'].items():
        if row[field] and row[field] not in allowed:
            fail('allowed_value', field, 'validity')
    unique = rules['unique_key']
    if row[unique] in duplicates:
        fail('duplicate_key', unique, 'uniqueness')
    reference = rules['reference_field']
    if row[reference] and row[reference] not in ids:
        fail('unknown_reference', reference, 'integrity')
    field = rules['date_field']
    if row[field]:
        try:
            observed = parse_date(row[field])
        except ValueError:
            fail('date_format', field, 'validity')
        else:
            age = (parse_date(rules['as_of_date']) - observed).days
            if age < 0 or age > rules['max_age_days']:
                fail('date_freshness', field, 'freshness')
    return errors


def evaluate(rows, rules, reference_ids):
    duplicates = {key for key, count in Counter(row[rules['unique_key']] for row in rows if row[rules['unique_key']]).items() if count > 1}
    accepted, rejected = [], []
    rule_counts, dimension_counts = Counter(), Counter()
    for number, row in enumerate(rows, 1):
        errors = validate_row(row, rules, reference_ids, duplicates)
        if not errors:
            accepted.append(row)
            continue
        rejected.append({'record_number': number, 'record': row, 'errors': errors})
        rule_counts.update(f"{err['rule']}:{err['field']}" for err in errors)
        dimension_counts.update({err['dimension'] for err in errors})
    total = len(rows)
    valid = len(accepted)
    percent = round(100 * valid / total, 2) if total else 0.0
    passed = total > 0 and valid * 100 >= rules['minimum_pass_rate_percent'] * total
    report = {'dataset': rules['dataset'], 'as_of_date': rules['as_of_date'],
              'input_records': total, 'accepted_records': valid, 'rejected_records': len(rejected),
              'pass_rate_percent': percent, 'minimum_pass_rate_percent': rules['minimum_pass_rate_percent'],
              'quality_gate': 'PASS' if passed else 'FAIL',
              'rule_failure_counts': dict(sorted(rule_counts.items())),
              'affected_rows_by_dimension': {dimension: dimension_counts[dimension] for dimension in
                  ('completeness', 'validity', 'uniqueness', 'integrity', 'freshness')}}
    return accepted, rejected, report
