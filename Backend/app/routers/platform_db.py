import csv
from datetime import date, datetime
from decimal import Decimal
import io
import json
import re
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Integer,
    JSON,
    Numeric,
    String,
    Table,
    cast,
    delete,
    func,
    insert,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import Base, get_db
from app.routers.platform_admin import SuperPlatformAdmin


router = APIRouter(prefix="/platform-admin/db", tags=["platform database"])

SENSITIVE_COLUMNS = {
    "password_hash",
    "whatsapp_access_token_encrypted",
    "manage_token_hash",
    "public_token_hash",
    "signature",
}

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|replace|attach|detach|grant|revoke|vacuum|reindex)\b",
    re.IGNORECASE,
)


class RowPayload(BaseModel):
    values: dict[str, Any]


class ReadOnlyQueryRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=4000)


def _get_table_or_404(table_name: str) -> Table:
    table = Base.metadata.tables.get(table_name)
    if table is None:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found.")
    return table


def _primary_key_column(table: Table):
    pks = list(table.primary_key.columns)
    if len(pks) != 1:
        raise HTTPException(
            status_code=400,
            detail=f"Table '{table.name}' does not have a single primary key.",
        )
    return pks[0]


def _serialize_value(column_name: str, value: Any) -> Any:
    if column_name in SENSITIVE_COLUMNS and value is not None:
        return "••••••••"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _serialize_row(table: Table, row_mapping: Any) -> dict[str, Any]:
    return {
        col.name: _serialize_value(col.name, row_mapping[col.name])
        for col in table.columns
    }


def _coerce_value(column, raw_value: Any) -> Any:
    if raw_value is None or raw_value == "":
        if column.nullable:
            return None
        if isinstance(column.type, String) and raw_value == "":
            return ""
        raise HTTPException(
            status_code=422,
            detail=f"Column '{column.name}' cannot be empty.",
        )

    col_type = column.type
    try:
        if isinstance(col_type, Boolean):
            if isinstance(raw_value, bool):
                return raw_value
            if isinstance(raw_value, str):
                lowered = raw_value.strip().lower()
                if lowered in {"true", "1", "yes"}:
                    return True
                if lowered in {"false", "0", "no"}:
                    return False
                raise ValueError("Invalid boolean")
            return bool(raw_value)
        if isinstance(col_type, Integer):
            return int(raw_value)
        if isinstance(col_type, Numeric):
            return Decimal(str(raw_value))
        if isinstance(col_type, DateTime):
            if isinstance(raw_value, datetime):
                return raw_value
            return datetime.fromisoformat(str(raw_value).replace("Z", "+00:00"))
        if isinstance(col_type, Date):
            if isinstance(raw_value, date):
                return raw_value
            return date.fromisoformat(str(raw_value)[:10])
        if isinstance(col_type, JSON):
            if isinstance(raw_value, (dict, list)):
                return raw_value
            return json.loads(str(raw_value))
        return str(raw_value)
    except Exception as error:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid value for '{column.name}': {error}",
        ) from error


def _column_meta(column) -> dict[str, Any]:
    return {
        "name": column.name,
        "type": str(column.type),
        "nullable": bool(column.nullable),
        "primary_key": bool(column.primary_key),
        "sensitive": column.name in SENSITIVE_COLUMNS,
    }


@router.get("/tables")
def list_tables(
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    result = []
    for name in sorted(Base.metadata.tables.keys()):
        table = Base.metadata.tables[name]
        count = db.scalar(select(func.count()).select_from(table)) or 0
        pks = [col.name for col in table.primary_key.columns]
        result.append(
            {
                "name": name,
                "row_count": int(count),
                "primary_key": pks[0] if len(pks) == 1 else None,
                "columns": [_column_meta(col) for col in table.columns],
            }
        )
    return result


@router.get("/tables/{table_name}")
def get_table_rows(
    table_name: str,
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
    search: str = Query(default="", max_length=120),
    order_by: str | None = Query(default=None),
    order_dir: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    table = _get_table_or_404(table_name)
    pk_col = _primary_key_column(table)

    base_query = select(table)
    count_query = select(func.count()).select_from(table)

    term = search.strip()
    if term:
        pattern = f"%{term}%"
        filters = [
            cast(col, String).ilike(pattern)
            for col in table.columns
            if col.name not in SENSITIVE_COLUMNS
        ]
        if filters:
            condition = or_(*filters)
            base_query = base_query.where(condition)
            count_query = count_query.where(condition)

    sort_col = table.columns.get(order_by) if order_by else pk_col
    if sort_col is None:
        sort_col = pk_col
    ordered = sort_col.desc() if order_dir == "desc" else sort_col.asc()

    total = db.scalar(count_query) or 0
    rows = db.execute(base_query.order_by(ordered).limit(limit).offset(offset)).mappings().all()

    return {
        "table": table.name,
        "primary_key": pk_col.name,
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "columns": [_column_meta(col) for col in table.columns],
        "rows": [_serialize_row(table, row) for row in rows],
    }


@router.post("/tables/{table_name}/rows", status_code=status.HTTP_201_CREATED)
def create_table_row(
    table_name: str,
    payload: RowPayload,
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    table = _get_table_or_404(table_name)
    pk_col = _primary_key_column(table)
    insert_values: dict[str, Any] = {}

    for col in table.columns:
        if col.primary_key and col.name not in payload.values:
            continue
        if col.name not in payload.values:
            continue
        raw = payload.values[col.name]
        if col.name in SENSITIVE_COLUMNS and (raw is None or raw == "" or raw == "••••••••"):
            continue
        insert_values[col.name] = _coerce_value(col, raw)

    if not insert_values:
        raise HTTPException(status_code=422, detail="No valid column values provided.")

    try:
        res = db.execute(insert(table).values(**insert_values))
        db.commit()
        inserted_pk = res.inserted_primary_key[0] if res.inserted_primary_key else insert_values.get(pk_col.name)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Constraint violation: {error.orig}") from error
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error

    row = db.execute(select(table).where(pk_col == inserted_pk)).mappings().first()
    return _serialize_row(table, row) if row else {"id": inserted_pk}


@router.patch("/tables/{table_name}/rows/{row_id}")
def update_table_row(
    table_name: str,
    row_id: str,
    payload: RowPayload,
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    table = _get_table_or_404(table_name)
    pk_col = _primary_key_column(table)
    coerced_pk = _coerce_value(pk_col, row_id)

    existing = db.execute(select(table).where(pk_col == coerced_pk)).mappings().first()
    if existing is None:
        raise HTTPException(status_code=404, detail="Row not found.")

    update_values: dict[str, Any] = {}
    for col in table.columns:
        if col.primary_key or col.name not in payload.values:
            continue
        raw = payload.values[col.name]
        if col.name in SENSITIVE_COLUMNS and (raw is None or raw == "" or raw == "••••••••"):
            continue
        update_values[col.name] = _coerce_value(col, raw)

    if not update_values:
        return _serialize_row(table, existing)

    try:
        db.execute(update(table).where(pk_col == coerced_pk).values(**update_values))
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Constraint violation: {error.orig}") from error
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error

    updated = db.execute(select(table).where(pk_col == coerced_pk)).mappings().first()
    return _serialize_row(table, updated)


@router.delete("/tables/{table_name}/rows/{row_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_table_row(
    table_name: str,
    row_id: str,
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
) -> None:
    table = _get_table_or_404(table_name)
    pk_col = _primary_key_column(table)
    coerced_pk = _coerce_value(pk_col, row_id)

    if table.name == "platform_admins" and coerced_pk == admin.id:
        raise HTTPException(
            status_code=409,
            detail="You cannot delete your own active administrator row.",
        )

    existing = db.execute(select(table).where(pk_col == coerced_pk)).first()
    if existing is None:
        raise HTTPException(status_code=404, detail="Row not found.")

    try:
        db.execute(delete(table).where(pk_col == coerced_pk))
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Cannot delete row because other records reference it.",
        ) from error


@router.get("/tables/{table_name}/export")
def export_table(
    table_name: str,
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
    fmt: Literal["csv", "json"] = Query(default="csv", alias="format"),
):
    table = _get_table_or_404(table_name)
    pk_col = _primary_key_column(table)
    rows = db.execute(select(table).order_by(pk_col.asc()).limit(5000)).mappings().all()
    serialized = [_serialize_row(table, row) for row in rows]

    if fmt == "json":
        return Response(
            content=json.dumps(serialized, indent=2, default=str),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{table.name}.json"'},
        )

    output = io.StringIO()
    fieldnames = [col.name for col in table.columns]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for item in serialized:
        writer.writerow(
            {
                key: json.dumps(val) if isinstance(val, (dict, list)) else val
                for key, val in item.items()
            }
        )
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{table.name}.csv"'},
    )


@router.post("/query")
def run_readonly_sql_query(
    request: ReadOnlyQueryRequest,
    admin: SuperPlatformAdmin,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sql = request.sql.strip().rstrip(";").strip()
    if not sql:
        raise HTTPException(status_code=422, detail="SQL query cannot be empty.")
    if ";" in sql:
        raise HTTPException(status_code=400, detail="Only a single SQL statement is allowed.")
    lowered = sql.lower()
    if not (lowered.startswith("select") or lowered.startswith("with") or lowered.startswith("explain")):
        raise HTTPException(
            status_code=400,
            detail="Only read-only SELECT, WITH, or EXPLAIN queries are permitted.",
        )
    if FORBIDDEN_SQL_PATTERN.search(sql):
        raise HTTPException(
            status_code=400,
            detail="Mutating or DDL keywords are not allowed in the SQL inspector.",
        )

    started = time.perf_counter()
    try:
        result = db.execute(text(sql))
        columns = list(result.keys())
        fetched = result.fetchmany(200)
        rows = [
            {
                col: _serialize_value(col, val)
                for col, val in zip(columns, row)
            }
            for row in fetched
        ]
    except SQLAlchemyError as error:
        raise HTTPException(status_code=400, detail=f"SQL error: {error}") from error

    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    return {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "duration_ms": duration_ms,
        "truncated": len(rows) == 200,
    }
