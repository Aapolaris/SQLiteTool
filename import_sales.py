#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Import sales CSV files into local SQLite storage."""

from __future__ import print_function

import argparse
import csv
import os
import re
import sqlite3
import sys
from decimal import Decimal, InvalidOperation


SCHEMAS = {
    "walkin": {
        "table": "walkin_sales",
        "fields": ["date", "order_id", "product", "quantity", "amount"],
        "unique": ["order_id", "product", "amount"],
    },
    "member": {
        "table": "member_sales",
        "fields": ["date", "order_id", "member_id", "product", "quantity", "amount"],
        "unique": ["order_id", "member_id", "product", "amount"],
    },
}


MONEY_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")
CENT = Decimal("0.01")


class RejectedRow(object):
    def __init__(self, line_number, reason):
        self.line_number = line_number
        self.reason = reason


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Import walkin/member sales CSV rows into SQLite."
    )
    parser.add_argument(
        "--type",
        required=True,
        choices=sorted(SCHEMAS.keys()),
        help="Sales table type. Must be specified manually: walkin or member.",
    )
    parser.add_argument("--csv", required=True, help="CSV file path to import.")
    parser.add_argument("--db", required=True, help="SQLite database file path.")
    return parser.parse_args(argv)


def ensure_tables(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS walkin_sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            order_id TEXT NOT NULL,
            product TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            amount TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(order_id, product, amount)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS member_sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            order_id TEXT NOT NULL,
            member_id TEXT NOT NULL,
            product TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            amount TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(order_id, member_id, product, amount)
        )
        """
    )
    conn.commit()


def is_blank_row(row):
    return not row or all((cell or "").strip() == "" for cell in row)


def normalize_header(row):
    return [(cell or "").strip() for cell in row]


def make_record(header, row, schema):
    fields = schema["fields"]
    if len(row) < len(header):
        raise ValueError("缺字段，期望 %d 列，实际 %d 列" % (len(header), len(row)))

    values = {}
    for index, name in enumerate(header):
        if name == "amount" and index == len(header) - 1 and len(row) > len(header):
            values[name] = ",".join(row[index:])
        elif index < len(row):
            values[name] = row[index]

    record = {}
    for field in fields:
        value = (values.get(field) or "").strip()
        if value == "":
            raise ValueError("%s 不能为空" % field)
        record[field] = value

    record["quantity"] = parse_quantity(record["quantity"])
    record["amount"] = parse_amount(record["amount"])
    return record


def parse_quantity(value):
    try:
        quantity = int(value)
    except ValueError:
        raise ValueError("quantity 不是正整数")
    if quantity <= 0 or str(quantity) != value.strip():
        raise ValueError("quantity 不是正整数")
    return quantity


def parse_amount(value):
    cleaned = value.strip()
    cleaned = cleaned.replace("¥", "").replace("￥", "")
    cleaned = cleaned.replace(",", "").replace(" ", "")
    if cleaned == "" or not MONEY_RE.match(cleaned):
        raise ValueError("amount 不是合法金额")
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError("amount 不是合法金额")
    if amount < 0:
        raise ValueError("amount 不能小于 0")
    return format(amount.quantize(CENT), "f")


def validate_header(header, schema):
    required = schema["fields"]
    missing = [field for field in required if field not in header]
    if missing:
        return "表头缺少字段：%s" % ", ".join(missing)

    unexpected = [field for field in header if field not in required]
    if unexpected:
        return "表头包含不属于该类型的字段：%s" % ", ".join(unexpected)

    if header != required:
        return "表头顺序不正确，期望：%s" % ", ".join(required)

    return None


def insert_record(conn, schema, record):
    fields = schema["fields"]
    table = schema["table"]

    placeholders = ", ".join(["?"] * len(fields))
    sql = "INSERT OR IGNORE INTO %s (%s) VALUES (%s)" % (
        table,
        ", ".join(fields),
        placeholders,
    )
    values = [record[field] for field in fields]
    cursor = conn.execute(sql, values)
    return cursor.rowcount == 1


def import_csv(csv_path, db_path, sales_type):
    schema = SCHEMAS[sales_type]
    stats = {
        "read": 0,
        "inserted": 0,
        "duplicates": 0,
        "rejected": 0,
    }
    rejections = []

    with sqlite3.connect(db_path) as conn:
        ensure_tables(conn)
        with open(csv_path, "r", newline="", encoding="utf-8-sig") as csv_file:
            reader = csv.reader(csv_file)
            try:
                header = normalize_header(next(reader))
            except StopIteration:
                print("CSV 文件为空：%s" % csv_path)
                return stats

            header_error = validate_header(header, schema)
            if header_error:
                raise ValueError(header_error)

            for line_number, row in enumerate(reader, start=2):
                stats["read"] += 1
                if is_blank_row(row):
                    rejections.append(RejectedRow(line_number, "空行"))
                    stats["rejected"] += 1
                    continue

                try:
                    record = make_record(header, row, schema)
                except ValueError as exc:
                    rejections.append(RejectedRow(line_number, str(exc)))
                    stats["rejected"] += 1
                    continue

                if insert_record(conn, schema, record):
                    stats["inserted"] += 1
                else:
                    stats["duplicates"] += 1

    for rejected in rejections:
        print("第 %d 行被拒绝：%s" % (rejected.line_number, rejected.reason))

    return stats


def print_summary(stats, db_path):
    print("导入完成")
    print("读取行数：%d" % stats["read"])
    print("成功插入：%d" % stats["inserted"])
    print("重复跳过：%d" % stats["duplicates"])
    print("拒绝行数：%d" % stats["rejected"])
    print("数据库：%s" % os.path.abspath(db_path))


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])
    try:
        stats = import_csv(args.csv, args.db, args.type)
    except (IOError, OSError, sqlite3.Error, ValueError) as exc:
        print("导入失败：%s" % exc, file=sys.stderr)
        return 1

    print_summary(stats, args.db)
    return 0


if __name__ == "__main__":
    sys.exit(main())
